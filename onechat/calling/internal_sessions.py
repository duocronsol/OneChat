"""Private site-local one-to-one call ledger service.

Not a whitelisted API, not a media adapter. No production entrypoint until
signaling, shared capacity, authenticated device claims and expiry scheduling
are qualified. No SDP, ICE candidates or device credentials stored here.
"""
import hashlib
import re

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from onechat.calling import extensions, session_state as state

DOCTYPE = "OneChat Call Session"
NONCE = re.compile(r"[0-9a-f]{32}\Z")
KEY = re.compile(r"[0-9a-f]{64}\Z")


def _deny():
    frappe.throw(_("Call is not available."), frappe.PermissionError)


def _registered(user):
    from onechat.calling.direct_agent import registered
    return registered(user)


def _lock(key):
    if not isinstance(key, str) or not KEY.fullmatch(key):
        _deny()
    rows = frappe.db.sql("select name from `tabOneChat Call Session` where name=%s for update", (key,))
    return frappe.get_doc(DOCTYPE, key, for_update=True) if rows else None


def _role(doc, user):
    if user == doc.caller:
        return "caller"
    if user == doc.callee:
        return "callee"
    _deny()


def _capacity(user, now):
    from onechat.calling.reservations import capacity_conflict
    if capacity_conflict(user, "", now, locking=True):
        return False
    # Treat stale sessions as busy until explicitly expired under the call
    # lock. This avoids accidentally creating two overlapping conversations.
    for field in ("caller", "callee"):
        if frappe.db.sql(
            f"select name from `tabOneChat Call Session` where {field}=%s "
            "and status in ('Ringing','Connecting','Connected') for update", (user,)
        ):
            return False
    return True


def public(doc):
    return {field: doc.get(field) for field in (
        "name", "transport", "caller", "callee", "caller_extension",
        "callee_extension", "status", "deadline", "accepted_at",
        "connected_at", "ended_at", "thread",
    )}


def create(caller, extension, nonce, held_kind=None, held_name=None, token=None, *, require_anchor=False):
    """Trusted caller identity supplied by the future authenticated adapter."""
    from onechat.calling.reservations import lock_user, available_agent
    extensions.validate_number(extension)
    if not isinstance(nonce, str) or not NONCE.fullmatch(nonce) or not _registered(caller):
        _deny()
    key = hashlib.sha256(f"{caller}\n{nonce}".encode()).hexdigest()
    existing = frappe.db.get_value(DOCTYPE, key, ["caller", "callee", "callee_extension"], as_dict=True)
    if existing and (existing.caller != caller or existing.callee_extension != extension):
        _deny()
    callee = existing.callee if existing else frappe.db.get_value(extensions.DOCTYPE, {"extension": extension}, "user")
    if not callee or callee == caller or not _registered(callee):
        _deny()
    # Same lock order as WhatsApp claims, deterministic for opposite dials.
    for user in sorted((caller, callee)):
        lock_user(user)
    if not _registered(caller) or not _registered(callee):
        _deny()
    old = _lock(key)
    if old:
        if old.caller != caller or old.callee != callee or old.callee_extension != extension or (
            require_anchor and not getattr(old, "anchored", 0)
        ):
            _deny()
        return public(old)
    # Snapshot and revalidate the mapping after locking the extension rows.
    numbers = {u: frappe.db.get_value(extensions.DOCTYPE, u, "extension", for_update=True)
               for u in sorted((caller, callee))}
    if not numbers[caller] or numbers[callee] != extension:
        _deny()
    if not available_agent(caller) or not available_agent(callee):
        frappe.throw(_("Agent is unavailable."))
    # User locks and extension row locks serialize DND changes with a new dial.
    if frappe.db.get_value(extensions.DOCTYPE,callee,"internal_dnd",for_update=True):
        frappe.throw(_("Agent is not accepting internal calls (Do Not Disturb)."))
    now = now_datetime()
    waiting=None
    if held_kind is not None or held_name is not None:
        from onechat.calling import internal_pair
        internal_pair.external_source(caller,held_kind,held_name,token)
        if not _capacity(callee,now):frappe.throw(_("Agent is busy."))
    elif not _capacity(caller,now):
        frappe.throw(_("Agent is busy."))
    elif not _capacity(callee,now):
        from onechat.calling.internal_waiting import source
        waiting=source(callee)
        if require_anchor or not waiting:frappe.throw(_("Agent is busy."))
    from onechat.calling import internal_anchor
    if require_anchor and not internal_anchor.configured():
        _deny()
    if require_anchor and not internal_anchor.available():
        _deny()
    from onechat.collaboration import threads, activity
    thread = threads.get_or_create_dm(caller, callee)
    doc = frappe.get_doc({"doctype": DOCTYPE, "session_key": key, "thread": thread,
        "transport": "Internal", "caller": caller, "callee": callee,
        "caller_extension": numbers[caller], "callee_extension": extension,
        "status": "Ringing", "deadline": state.phase_deadline("Ringing", now)})
    if internal_anchor.configured():
        if require_anchor or internal_anchor.available():
            doc.anchored=1
        elif held_kind is not None or held_name is not None or waiting or frappe.conf.get(internal_anchor.GATE) is True:
            # Never use peer-to-peer for a paired/waiting call; ordinary
            # unpaired calls may retain the existing P2P path if an older
            # or temporarily unavailable sidecar has no anchor capability.
            frappe.throw(_("Internal media service is unavailable."))
    if require_anchor and not getattr(doc, "anchored", 0):
        _deny()
    if waiting:
        if not doc.anchored:_deny()
        doc.waiting_kind,doc.waiting_source=waiting[:2]
    doc.insert(ignore_permissions=True)
    activity.project_call(doc)
    return public(doc)


def get(key, user):
    """Participant-scoped projection; no general document read access."""
    if not _registered(user) or not isinstance(key, str) or not KEY.fullmatch(key):
        _deny()
    if not frappe.db.exists(DOCTYPE, key):
        _deny()
    doc = frappe.get_doc(DOCTYPE, key)
    _role(doc, user)
    return public(doc)


def _apply(doc, action, role):
    now = now_datetime()
    try:
        changes = state.advance(doc.status, action, role, now,
                                get_datetime(doc.deadline) if doc.deadline else None)
    except state.StateError:
        frappe.throw(_("Call action is not available."))
    if changes:
        if changes.get("status") in state.FINAL:
            changes.update(caller_held=0,callee_held=0)
        doc.update(changes)
        doc.save(ignore_permissions=True)
        if changes.get("status") in state.FINAL and getattr(doc,"anchored",0):
            frappe.enqueue("onechat.calling.internal_anchor.cleanup",name=doc.name,queue="short",enqueue_after_commit=True)
        from onechat.collaboration import activity
        activity.project_call(doc)
    return public(doc)


def participant_action(key, user, action):
    if action not in ("accept", "reject", "cancel", "hangup") or not _registered(user):
        _deny()
    doc = _lock(key)
    if not doc:
        _deny()
    role = _role(doc, user)
    return _apply(doc, action, role)


def service_action(key, action):
    """Trusted media adapter/expiry worker only; never expose this via RPC."""
    if action not in ("media_connected", "media_failed", "expire"):
        raise ValueError("Invalid service action")
    doc = _lock(key)
    if not doc:
        return None
    return _apply(doc, action, "service")

def expire_pending():
    """Bounded scheduler sweep; commit each isolated transition, never revive."""
    if not frappe.db.table_exists(DOCTYPE):
        return
    now=now_datetime()
    names=frappe.get_all(DOCTYPE,filters={"status":["in",["Ringing","Connecting"]],
        "deadline":["<=",now]},pluck="name",order_by="deadline asc",limit_page_length=100)
    for name in names:
        try:
            service_action(name,"expire")
            frappe.db.commit()
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title="OneChat internal call expiry",message="Internal call expiry failed; retry on next sweep.")

    from onechat.calling.internal_signal import expire_connected, expire_revoked
    expire_revoked()
    expire_connected()
    from onechat.calling.attended import sweep
    sweep()
    from onechat.calling.outbound_attended import sweep as sweep_outbound
    sweep_outbound()
    from onechat.calling.internal_transfer import sweep as sweep_internal_transfer
    sweep_internal_transfer()
    from onechat.calling.conference_conversion import sweep as sweep_conversion
    sweep_conversion()
