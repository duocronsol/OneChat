"""Explicit, terminal voice-to-chat follow-up. No chat worker owns live media.

One attempt per call. An ambiguous provider result is never retried automatically.
This is a literal follow-up, not arbitrary chat graph continuation.
"""
import re
from onechat.calling.graph import GraphError
from onechat.calling.publish import text_value

PROMPT = "To end this call and request a WhatsApp message from our team if available, press one. To end without a message, press two."
PENDING = "Pending"
PROCESSING = "Processing"
TERMINAL = {"Sent", "Flow started", "Flow failed", "Failed", "Uncertain", "Expired"}


def validate(config):
    if not isinstance(config, dict) or set(config) - {"message"}:
        raise GraphError("Invalid voice-to-chat settings.")
    message = text_value(config, "message", 1024)
    if "{{" in message or "}}" in message:
        raise GraphError("Use literal follow-up text.")
    return message


def enabled_for(account):
    from onechat.calling.settings import feature
    from onechat.calling.ledger import account_enabled
    return bool(account_enabled(account) and feature(account,"voice_chat_handoff"))


def stage(doc, message):
    from frappe.utils import now_datetime, add_to_date
    if doc.status != "IVR" or doc.first_agent_at or not doc.contact or not enabled_for(doc.account):
        return False
    if getattr(doc, "chat_handoff_status", None):
        return False
    from onechat.inbox import issue_security
    if issue_security.managed(doc.contact):
        try:
            issue = authorized_issue(doc, lock=True)
        except Exception:
            return False
        if not issue:
            return False
        doc.chat_handoff_issue = issue.name
    doc.chat_handoff_text = validate({"message": message})
    doc.chat_handoff_status = PENDING
    doc.chat_handoff_until = add_to_date(now_datetime(), minutes=5)
    return True


def authorized_issue(doc, *, lock=False):
    """Recheck the exact bound issue and configured automation principal."""
    import frappe
    from onechat.automation.run_as import automation_user
    from onechat.calling.ledger import exact_contact
    from onechat.inbox import issue_store as store
    from onechat.workspace.session import can_read, can
    name = getattr(doc, "conversation", None)
    user = automation_user()
    if (not name or not user or user in ("Administrator", "Guest") or not doc.contact
            or exact_contact(doc.account, doc.peer) != doc.contact or not enabled_for(doc.account)):
        return None
    if lock:
        store.lock_contact(doc.contact, doc.account)
        if exact_contact(doc.account, doc.peer) != doc.contact:
            return None
    row = frappe.db.get_value(store.ISSUE, {"name": name, "contact": doc.contact,
        "whatsapp_account": doc.account, "issue_access_state": "Verified",
        "status": ["in", ["Open", "Pending"]]}, store.FIELDS, as_dict=True, for_update=lock)
    if not row or not store.allowed(row, user) or not can_read(store.ISSUE, name, user) or not can("OneChat Message", "create", user=user):
        return None
    return row


def flow_target(doc, cfg, *, lock=False):
    import frappe
    from onechat.automation import composition, run_as, engine
    from onechat.inbox import contact_accounts
    from onechat.workspace.session import can_read
    issue = authorized_issue(doc, lock=lock)
    if not issue:
        return None
    user = run_as.automation_user()
    row, _rev, version, entry = composition.published(cfg["flow"])
    if (version != cfg.get("version") or not composition.allowed_entry(entry)
            or not composition.compatible(entry, "WhatsApp", doc.account)
            or not can_read(composition.FLOW, row.name, user)
            or not frappe.db.exists("OneChat Contact", {"name": doc.contact, "disable": 0, "opted_out": 0})
            or frappe.db.exists(engine.SESSION, {"issue_conversation": issue.name, "status": ["in", ["Running", "Waiting"]]})):
        return None
    window = next((x for x in contact_accounts.rows_of(doc.contact) if x.account == doc.account), None)
    return issue if window and contact_accounts.window_open(window) else None


def flow_available(name, cfg):
    import frappe
    from onechat.calling.ledger import lock
    try:
        doc = lock(name)
        return bool(doc and doc.status == "IVR" and not doc.first_agent_at and flow_target(doc, cfg, lock=True))
    except Exception:
        return False
    finally:
        frappe.db.rollback()


def stage_flow(doc, cfg):
    from frappe.utils import now_datetime, add_to_date
    if doc.status != "IVR" or doc.first_agent_at or getattr(doc, "chat_handoff_status", None):
        return False
    try:
        issue = flow_target(doc, cfg, lock=True)
    except Exception:
        return False
    if not issue:
        return False
    doc.chat_handoff_flow = cfg["flow"]
    doc.chat_handoff_flow_version = cfg["version"]
    doc.chat_handoff_issue = issue.name
    doc.chat_handoff_status = PENDING
    doc.chat_handoff_until = add_to_date(now_datetime(), minutes=5)
    return True


def finish_media(doc):
    """Require provider acknowledgement and local closure before message send."""
    import frappe
    from onechat.calling.meta import send
    from onechat.calling.ledger import ACCOUNT, control
    try:
        account = frappe.get_doc(ACCOUNT, doc.account)
        if str(account.phone_id) != doc.phone_id:
            raise GraphError("Calling account changed.")
        send(account, doc.call_id, "terminate")
    finally:
        if control(doc, "close").get("ok") is not True:
            raise GraphError("Local media closure could not be confirmed.")


def deliver(doc):
    import frappe
    from onechat.automation.run_as import automation_user, switched
    from onechat.calling.ledger import exact_contact
    from onechat.inbox import accounts, contact_accounts, conversations, visibility
    from onechat.workspace import numbers
    from onechat.workspace.session import require
    user = automation_user()
    if not user or user in ("Administrator", "Guest") or not enabled_for(doc.account):
        raise GraphError("Follow-up is unavailable.")
    if exact_contact(doc.account, doc.peer) != doc.contact:
        raise GraphError("Contact identity changed.")
    from onechat.inbox import issue_security
    scoped = getattr(doc, "chat_handoff_issue", None)
    target = getattr(doc, "chat_handoff_flow", None)
    scoped = scoped if isinstance(scoped, str) and scoped else None
    target = target if isinstance(target, str) and target else None
    if target:
        if not scoped or scoped != doc.conversation:
            raise GraphError("Conversation changed.")
        issue = flow_target(doc, {"flow": target, "version": doc.chat_handoff_flow_version}, lock=True)
        if not issue or issue.name != scoped:
            raise GraphError("Chat continuation is unavailable.")
        from onechat.automation import engine
        result = engine.start(target, {"trigger": "voice_handoff"}, contact=doc.contact,
            phone=doc.peer, account=doc.account, version=doc.chat_handoff_flow_version,
            issue_conversation=issue.name)
        return (result.name, result.status)  # preserve execution evidence, not a message ID
    message = validate({"message": doc.chat_handoff_text})
    with switched(user):
        conversations.guard()
        if scoped:
            issue = authorized_issue(doc, lock=True)
            if not issue or issue.name != scoped:
                raise GraphError("Conversation changed.")
        else:
            if issue_security.managed(doc.contact):
                raise GraphError("A verified conversation is required.")
            visibility.check(doc.contact)
            accounts.pick(doc.contact, doc.account)
        require("OneChat Message", "create")
        if doc.account in numbers.hidden():
            raise GraphError("Account hidden.")
        row = frappe.get_doc("OneChat Contact", doc.contact)
        if (row.disable or row.opted_out or row.channel != "WhatsApp" or row.whatsapp_account != doc.account
            or row.wa_number != doc.peer or not re.fullmatch(r"[0-9]{7,15}", row.wa_number or "")):
            raise GraphError("Contact identity changed.")
        window = next((r for r in contact_accounts.rows_of(doc.contact) if r.account == doc.account), None)
        if not window or not contact_accounts.window_open(window):
            raise GraphError("A current WhatsApp message window is required.")
        msg = frappe.get_doc({"doctype":"OneChat Message","type":"Outgoing","message_type":"Manual",
            "source":"Bot","content_type":"text","whatsapp_account":doc.account,"to":doc.peer,
            "reference_doctype":"OneChat Contact","reference_name":doc.contact,"message":message})
        msg.flags.onechat_flow = True
        if scoped:
            msg.update({"whatsapp_contact": doc.contact, "issue_conversation": scoped,
                "issue_route_state": "Linked", "reference_doctype": "OneChat Conversation", "reference_name": scoped})
            msg.flags.onechat_issue_writer = True
        msg.insert()
        if not msg.message_id or msg.status != "Success":
            raise GraphError("Message acceptance could not be confirmed.")
        return msg.name


def run(name):
    import frappe
    from frappe.utils import get_datetime, now_datetime
    from onechat.calling.ledger import lock, terminate_media
    doc = lock(name)
    if not doc or doc.chat_handoff_status != PENDING:
        frappe.db.rollback()
        return
    allowed = (doc.status == "Completed" and not doc.first_agent_at and enabled_for(doc.account)
        and doc.chat_handoff_until and get_datetime(doc.chat_handoff_until) > now_datetime())
    doc.chat_handoff_status = PROCESSING if allowed else "Expired"
    if not allowed:
        doc.chat_handoff_text = None
    doc.save(ignore_permissions=True)
    frappe.db.commit() # durable claim before external effects
    if not allowed:
        # Never terminate media now owned by an agent, even if a stale
        # pending request survives an inconsistent state.
        if doc.status == "Completed" and not doc.first_agent_at:
            terminate_media(name)
        return
    status, message, flow_session = "Failed", None, None
    try:
        finish_media(doc)
        # Permission and window checks occur again after media closure.
        # Unknown send outcomes are not eligible for another send attempt.
        if get_datetime(doc.chat_handoff_until) <= now_datetime():
            raise GraphError("Follow-up request expired.")
        status = "Uncertain"
        result = deliver(doc)
        target = getattr(doc, "chat_handoff_flow", None)
        if isinstance(target, str) and target:
            flow_session, flow_status = result
            status = "Flow failed" if flow_status == "Failed" else "Flow started"
        else:
            message, status = result, "Sent"
    except Exception:
        # Never log provider responses, caller data, or message body here.
        frappe.db.rollback()
    final = lock(name)
    if final and final.chat_handoff_status == PROCESSING:
        final.chat_handoff_status = status
        final.chat_handoff_message = message
        if flow_session:
            final.chat_handoff_flow_session = flow_session
        final.chat_handoff_text = None
        final.save(ignore_permissions=True)
        frappe.db.commit()
    else:
        frappe.db.rollback()


def sweep():
    """Recover unscheduled pending work, retire ambiguous stale claims."""
    import frappe
    from frappe.utils import now_datetime, get_datetime
    from onechat.calling.ledger import CALL, lock, terminate_media
    if not frappe.db.table_exists(CALL) or not frappe.db.has_column(CALL, "chat_handoff_status"):
        return
    names = frappe.get_all(CALL, filters={"chat_handoff_status": ["in", [PENDING, PROCESSING]]},
        pluck="name", order_by="chat_handoff_until asc", limit_page_length=100)
    for name in names:
        doc = lock(name)
        if not doc or doc.chat_handoff_status not in (PENDING, PROCESSING):
            frappe.db.rollback()
            continue
        if doc.chat_handoff_status == PENDING:
            frappe.db.rollback()
            frappe.enqueue("onechat.calling.chat_handoff.run", name=name, queue="short", timeout=120)
        elif doc.chat_handoff_until and get_datetime(doc.chat_handoff_until) <= now_datetime():
            doc.chat_handoff_status = "Uncertain"
            doc.chat_handoff_text = None
            doc.save(ignore_permissions=True)
            frappe.db.commit()
            if doc.status == "Completed" and not doc.first_agent_at:
                terminate_media(name)
        else:
            frappe.db.rollback()
