"""Voice conversation actions. Only the authenticated inbound call worker invokes these.

References identify an issue within a verified contact/account; they are never
credentials. DTMF stays in worker memory and no value is persisted in call trace.
"""
import hashlib
import re

from onechat.calling.graph import GraphError
from onechat.calling.publish import text_value, bounded_int

ACTIONS = frozenset({"issue_create", "issue_select", "issue_subject", "issue_assign",
                     "issue_split", "issue_link", "issue_resolve"})
SELECTOR = "issue_selection"
MAX_CANDIDATES = 500
REFERENCE_DIGITS = 8


def reference(name):
    return str(int(hashlib.sha256(name.encode()).hexdigest()[:16], 16) % 10**REFERENCE_DIGITS).zfill(REFERENCE_DIGITS)


def valid_reference(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9]{8}", value))


def literal(cfg, key, limit=140):
    value = text_value(cfg, key, limit).strip()
    if "{{" in value or "}}" in value:
        raise GraphError("Use literal conversation action values in voice flows.")
    return value


def validate(kind, cfg, team_exists, user_exists):
    if kind in ("issue_create", "issue_subject", "issue_split"):
        keys = {"subject"}
        literal(cfg, "subject")
    elif kind in ("issue_select", "issue_link"):
        mode = cfg.get("mode", "reference")
        allowed = {"reference", "subject", "current"} if kind == "issue_select" else {"reference", "subject", "previous"}
        if mode not in allowed:
            raise GraphError("Invalid conversation selection method.")
        keys = {"mode", "subject", "prompt", "timeout", "retries"}
        if mode == "reference":
            literal(cfg, "prompt", 2000)
            bounded_int(cfg, "timeout", 1, 60, 20)
            bounded_int(cfg, "retries", 0, 3, 1)
        elif mode == "subject":
            literal(cfg, "subject")
    elif kind == "issue_assign":
        keys = {"mode", "agent", "team"}
        mode = cfg.get("mode", "agent")
        if mode == "agent":
            if not user_exists(literal(cfg, "agent")):
                raise GraphError("Choose an eligible OneChat agent.")
            if cfg.get("team") and not team_exists(literal(cfg, "team")):
                raise GraphError("Choose an eligible team.")
        elif mode == "team":
            if not team_exists(literal(cfg, "team")):
                raise GraphError("Choose an eligible team.")
        else:
            raise GraphError("Invalid conversation assignment mode.")
    elif kind == "issue_resolve":
        keys = set()
    elif kind == SELECTOR:
        keys = {"prompt", "timeout", "retries"}
        literal(cfg, "prompt", 2000)
        bounded_int(cfg, "timeout", 1, 60, 10)
        bounded_int(cfg, "retries", 0, 3, 1)
    else:
        raise GraphError("Unsupported conversation action.")
    if set(cfg) - keys:
        raise GraphError("Invalid conversation action configuration.")


def by_reference(rows, value):
    if not valid_reference(value) or len(rows) > MAX_CANDIDATES:
        return None
    found = [r for r in rows if reference(r.name) == value]
    return found[0] if len(found) == 1 else None


def scope(call, *, open_only=True):
    """Fetch exact verified binding, never select a latest conversation."""
    import frappe
    from onechat.inbox import issue_store as store
    if not call.get("conversation"):
        return None
    row = frappe.db.get_value(store.ISSUE, {"name": call.conversation, "contact": call.contact,
        "whatsapp_account": call.account, "issue_access_state": "Verified"}, store.FIELDS,
        as_dict=True, for_update=True)
    return row if row and (not open_only or row.status in ("Open", "Pending")) else None


def choose(call, cfg, digits, current, *, link=False):
    import frappe
    from onechat.inbox import issue_store as store
    mode = cfg.get("mode", "reference")
    if mode == "current":
        return current if current and current.status in ("Open", "Pending") else None
    filters = {"contact": call.contact, "whatsapp_account": call.account, "issue_access_state": "Verified"}
    if not link:
        filters["status"] = ["in", ["Open", "Pending"]]
    if mode == "previous":
        if not current or not current.previous_conversation:
            return None
        filters["name"] = current.previous_conversation
    elif mode == "subject":
        filters["subject"] = literal(cfg, "subject")
    rows = frappe.get_all(store.ISSUE, filters=filters, fields=store.FIELDS,
        limit_page_length=MAX_CANDIDATES + 1 if mode == "reference" else 2)
    if mode == "reference":
        row = by_reference(rows, digits)
    elif mode == "subject":
        # MariaDB collation may be case-insensitive; accept exact text only.
        found = [r for r in rows if r.subject == cfg["subject"].strip()]
        row = found[0] if len(rows) == 1 and len(found) == 1 else None
    else:
        row = rows[0] if len(rows) == 1 else None
    if not row:
        return None
    filters["name"] = row.name
    return frappe.db.get_value(store.ISSUE, filters, store.FIELDS, as_dict=True, for_update=True)


def bind(call, row, previous=None):
    import frappe
    from onechat.calling.ledger import CALL
    from onechat.inbox import issue_store as store
    # One call row is the authoritative binding; no synthetic WhatsApp message.
    frappe.db.set_value(CALL, call.name, "conversation", row.name, update_modified=False)
    store.visibility.invalidate_access([row.assigned_to, previous.assigned_to if previous else None])


def may_begin(call):
    """No silent historical cutover for an unmanaged legacy contact."""
    import frappe
    from onechat.inbox import issue_security as security, issue_store as store
    if not security.ready():
        return False
    if security.managed(call.contact):
        return True
    from frappe.utils import cint
    return bool(cint(frappe.db.get_single_value("OneChat Settings", "issue_inbox_enabled"))
        and not frappe.db.exists(store.MESSAGE, {"whatsapp_contact": call.contact})
        and not frappe.db.exists(store.MESSAGE, {"reference_doctype": store.CONTACT, "reference_name": call.contact})
        and not frappe.db.exists(store.ISSUE, {"contact": call.contact}))


def assign(row, cfg):
    import frappe
    from frappe.utils import cint
    from onechat.inbox import issue_store as store, routing
    mode = cfg.get("mode", "agent")
    team = cfg.get("team") or (row.team if mode == "agent" else None)
    chosen = None
    if mode == "team":
        settings = routing.config()
        agents = [a for a in routing.eligible_agents(settings, team)
                  if store.enabled_agent(a.user) and store.account_allowed(row.whatsapp_account, a.user)]
        loads = routing.open_load([a.user for a in agents]) if agents else {}
        # Include independently assigned issues, not just legacy contact load.
        for a in agents:
            loads[a.user] = loads.get(a.user, 0) + frappe.db.count(
                store.ISSUE, {"assigned_to": a.user, "issue_access_state": "Verified",
                              "status": ["in", ["Open", "Pending"]]})
        cap = cint(settings.get("assign_capacity"))
        chosen = min((a for a in agents if not cap or loads[a.user] < cap),
                     key=lambda a: (loads[a.user], *routing.turn(a)), default=None)
        user = chosen.user if chosen else None
    else:
        user = cfg.get("agent")
    if not user:
        return False
    store.validate_owner(row.whatsapp_account, user, team)
    frappe.db.set_value(store.ISSUE, row.name, {"assigned_to": user, "team": team}, update_modified=False)
    if chosen:
        routing.mark_assigned(chosen)
    store.visibility.invalidate_access([row.assigned_to, user])
    return True


def apply(name, kind, cfg, digits=None):
    """One committed mutation per bounded live IVR effect. Failure rolls back.

    Call row then contact row follows existing ledger/assignment order; no
    network or speech operations while locked. Never replay a claimed worker.
    """
    import frappe
    from frappe.utils import now_datetime, time_diff_in_seconds
    from onechat.calling import ledger
    from onechat.automation import engine, run_as
    from onechat.inbox import issue_store as store, issue_assignment
    from onechat.workspace import session
    try:
        call = ledger.lock(name)
        if (not call or call.status != "IVR" or call.first_agent_at or not call.contact
                or not call.ivr_started_at or not ledger.account_enabled(call.account)
                or ledger.exact_contact(call.account, call.peer) != call.contact):
            return False
        actor = run_as.automation_user()
        if not actor or actor in ("Guest", "Administrator") or not store.enabled_agent(actor) or not store.account_allowed(call.account, actor) or not session.can(store.ISSUE, "write", user=actor):
            return False
        store.lock_contact(call.contact, call.account)
        if ledger.exact_contact(call.account, call.peer) != call.contact or not may_begin(call):
            return False
        current = scope(call, open_only=False)
        # A legacy/review/resolved binding cannot be silently converted.
        if call.conversation and not current:
            return False
        if kind == "issue_select":
            target = choose(call, cfg, digits, current)
            if not target:
                return False
            bind(call, target, current)
        elif kind == "issue_create" or kind == "issue_split":
            if kind == "issue_split" and (not current or current.status not in ("Open", "Pending")):
                return False
            owner, team = ((current.assigned_to, current.team) if current else
                           issue_assignment.pick(call.contact, call.account))
            target = store.create(call.contact, call.account, literal(cfg, "subject"),
                previous=current.name if current else None, assigned_to=owner, team=team)
            # Split moves the live call only; no past message or attachment.
            bind(call, target, current)
        elif not current or current.status not in ("Open", "Pending"):
            return False
        elif kind == "issue_subject":
            frappe.db.set_value(store.ISSUE, current.name, "subject", literal(cfg, "subject"), update_modified=False)
            store.visibility.invalidate_access([current.assigned_to])
        elif kind == "issue_assign":
            if not assign(current, cfg):
                return False
        elif kind == "issue_link":
            target = choose(call, cfg, digits, current, link=True)
            if (not target or target.name == current.name
                    or (current.assigned_to, current.team) != (target.assigned_to, target.team)
                    or (current.related_conversation and current.related_conversation != target.name)):
                return False
            frappe.db.set_value(store.ISSUE, current.name, "related_conversation", target.name, update_modified=False)
            store.visibility.invalidate_access([current.assigned_to])
        elif kind == "issue_resolve":
            engine.stop_open_sessions(call.contact, "Resolved by voice flow", issue_conversation=current.name)
            stamp = now_datetime()
            frappe.db.set_value(store.ISSUE, current.name, {
                "status": "Resolved", "resolved_at": stamp, "resolved_by": actor,
                "issue_sla_due_at": None, "issue_sla_breached": 0,
                "issue_bot_session": None, "bot_flow": None, "issue_snoozed_until": None,
                "resolution_seconds": max(0, int(time_diff_in_seconds(stamp, current.opened_at))) if current.opened_at else 0,
            }, update_modified=False)
            store.visibility.invalidate_access([current.assigned_to])
        else:
            return False
        frappe.db.commit()
        return True
    except Exception:
        # Caller reference, prompts and private exceptions must not be logged.
        return False
    finally:
        # End failed/read-only transactions before the next media operation.
        frappe.db.rollback()
