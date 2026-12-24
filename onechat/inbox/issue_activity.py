"""Issue-only chronological history. No contact-wide Version or note reads."""
import json

import frappe
from frappe.utils import get_datetime, get_fullname

from onechat.inbox import issue_store as store
from onechat.workspace import session

EVENTS = {"assigned_to", "team", "status", "subject", "labels", "issue_snoozed_until",
          "related", "split", "flow_started", "flow_stopped", "note_edited", "note_deleted", "issue_archived", "issue_retention_hold", "issue_purged_at"}
KINDS = {"message", "note", "activity", "action", "call", "milestone"}
ASSIGNMENT_SOURCES = {"automatic", "manual", "inherited", "split", "flow", "flow_handover",
                      "flow_error_handover", "ivr", "flow_inherited"}


def record(row, action, old=None, new=None, *, actor=None, automation=False, source=None):
    """Persist a scoped event in Frappe's existing Version audit store atomically."""
    if action not in EVENTS:
        raise ValueError("Unsupported issue activity")
    if old == new and action not in {"related", "split", "flow_started", "flow_stopped", "note_edited", "note_deleted"}:
        return
    value = {"action": action, "old": old, "new": new, "contact": row.contact,
             "account": row.whatsapp_account, "actor": actor or frappe.session.user,
             "automation": bool(automation)}
    if action == "assigned_to" and isinstance(source, str) and source in ASSIGNMENT_SOURCES:
        value["source"] = source
    frappe.get_doc({"doctype": "Version", "ref_doctype": store.ISSUE, "docname": row.name,
        "data": frappe.as_json({"changed": [], "added": [], "removed": [], "row_changed": [],
                               "onechat_issue_activity": value})}).insert(ignore_permissions=True)


def change_locked(row, updates, *, actor=None, automation=False, source=None):
    """Trusted caller owns the exact contact/issue transaction and validation."""
    changed = {key: val for key, val in updates.items() if (row.get(key) or None) != (val or None)}
    if not changed:
        return
    frappe.db.set_value(store.ISSUE, row.name, changed, update_modified=False)
    for key, val in changed.items():
        if key in EVENTS:
            record(row, key, row.get(key), val, actor=actor, automation=automation, source=source)


def key(item):
    return (get_datetime(item["creation"]), item["kind"], item["name"])


def parse_cursor(cursor):
    if not cursor:
        return None
    if isinstance(cursor, str):
        try:
            cursor = json.loads(cursor)
        except ValueError:
            store.deny()
    if not isinstance(cursor, dict) or set(cursor) != {"creation", "kind", "name"} or cursor["kind"] not in KINDS:
        store.deny()
    if not isinstance(cursor["name"], str) or not 0 < len(cursor["name"]) <= 140 or not isinstance(cursor["creation"], str) or len(cursor["creation"]) > 35:
        store.deny()
    try:
        return get_datetime(cursor["creation"]), cursor["kind"], cursor["name"]
    except (ValueError, TypeError):
        store.deny()


def source(doctype, filters, fields, kind, cursor, limit):
    """Keyset page of a single source, including ties across and within kinds."""
    def fetch(extra):
        return frappe.get_all(doctype, filters={**filters, **extra}, fields=fields,
            order_by="creation desc,name desc", limit_page_length=limit)
    if not cursor:
        rows = fetch({})
    else:
        stamp, previous_kind, name = cursor
        if kind == previous_kind:
            rows = fetch({"creation": stamp, "name": ["<", name]})
            if len(rows) < limit:
                rows += fetch({"creation": ["<", stamp]})[:limit-len(rows)]
        else:
            rows = fetch({"creation": ["<=" if kind < previous_kind else "<", stamp]})
    return [dict(item, kind=kind) for item in rows]


def person(user):
    if not user or user == "Guest":
        return None
    return get_fullname(user) or user


def project_version(item, row):
    try:
        event = json.loads(item["data"]).get("onechat_issue_activity") or {}
    except (ValueError, TypeError, AttributeError):
        return None
    if (event.get("contact"), event.get("account")) != (row.contact, row.whatsapp_account) or event.get("action") not in EVENTS:
        return None
    action = event["action"]
    old, new = event.get("old"), event.get("new")
    if action == "assigned_to":
        old, new = person(old), person(new)
    return {"name": item["name"], "creation": item["creation"], "kind": "activity",
        "action": action, "actor": person(event.get("actor")), "automation": bool(event.get("automation")),
        "old": old, "new": new, "source": event.get("source") if action == "assigned_to" and isinstance(event.get("source"), str) and event.get("source") in ASSIGNMENT_SOURCES else None}


def note_projection(item, user):
    from onechat.inbox.conversations import note_text
    item["owner_name"] = person(item.get("owner"))
    item["text"] = note_text(item.get("content"))
    # No HTML or mentions metadata in this projection.
    item.pop("content", None)
    item["can_edit"] = bool((item.get("owner") == user or session.is_admin(user))
        and session.can("OneChat Note", "write", user=user))
    item["can_delete"] = bool((item.get("owner") == user or session.is_admin(user))
        and session.can("OneChat Note", "delete", user=user))
    return item


def page(row, user, limit, cursor=None, calls=()):
    """Merge independently bounded streams, then hydrate only visible messages.

    Existing issue notes are linked by exact issue/contact. Historical
    opening and resolution dates are factual milestones, not invented audit.
    """
    if row.issue_access_state != "Verified" or not store.allowed(row, user):
        store.deny()
    cursor = parse_cursor(cursor)
    limit = min(100, max(1, int(limit)))
    n = limit + 1
    msgfilters = {"issue_conversation": row.name, "whatsapp_contact": row.contact,
        "whatsapp_account": row.whatsapp_account, "issue_route_state": "Linked"}
    items = source(store.MESSAGE, msgfilters, ["name", "creation"], "message", cursor, n)
    if session.can_read("OneChat Note", user=user):
        notes = source("OneChat Note", {"issue_conversation": row.name, "reference_doctype": store.CONTACT,
            "reference_docname": row.contact}, ["name", "creation", "modified", "owner", "title", "content"], "note", cursor, n)
        items += [note_projection(item, user) for item in notes]
    rows = source("Version", {"ref_doctype": store.ISSUE, "docname": row.name, "data": ["like", '%"onechat_issue_activity"%']},
        ["name", "creation", "data"], "activity", cursor, n)
    items += [event for item in rows if (event := project_version(item, row))]
    # Only a sanitized action title, never administrative log results or inputs.
    actions = source("OneChat Action Log", {"issue_conversation": row.name, "contact": row.contact},
        ["name", "creation", "action_key", "actor"], "action", cursor, n)
    items += [dict(item, actor=person(item["actor"])) for item in actions]
    for call in calls:
        item = dict(call, kind="call")
        if item.get("name") and item.get("creation") and (not cursor or key(item) < cursor):
            items.append(item)
    milestones = []
    if row.opened_at:
        milestones.append(dict(name="opened", kind="milestone", creation=row.opened_at, action="opened"))
    if row.status == "Resolved" and row.resolved_at:
        milestones.append(dict(name="resolved", kind="milestone", creation=row.resolved_at, action="resolved",
            actor=person(row.resolved_by), reason=row.resolution_reason, note=row.resolution_note))
    items += [item for item in milestones if not cursor or key(item) < cursor]
    items.sort(key=key, reverse=True)
    selected = items[:limit]
    names = [item["name"] for item in selected if item["kind"] == "message"]
    messages = store.message_rows(row.name, user, limit=limit, names=names) if names else []
    return {"messages": messages, "entries": [item for item in selected if item["kind"] != "message"],
        "cursor": {k: str(selected[-1][k]) for k in ("creation","kind","name")} if selected else None,
        "has_more": len(items) > limit}
