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
TERMINAL = {"Sent", "Failed", "Uncertain", "Expired"}


def validate(config):
    if not isinstance(config, dict) or set(config) - {"message"}:
        raise GraphError("Invalid voice-to-chat settings.")
    message = text_value(config, "message", 1024)
    if "{{" in message or "}}" in message:
        raise GraphError("Use literal follow-up text.")
    return message


def enabled_for(account):
    import frappe
    from onechat.calling.ledger import account_enabled
    values = frappe.conf.get("onechat_voice_chat_handoff_accounts") or []
    return bool(account and account_enabled(account) and isinstance(values, list) and account in values)


def stage(doc, message):
    from frappe.utils import now_datetime, add_to_date
    if doc.status != "IVR" or doc.first_agent_at or not doc.contact or not enabled_for(doc.account):
        return False
    if getattr(doc, "chat_handoff_status", None):
        return False
    doc.chat_handoff_text = validate({"message": message})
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
    message = validate({"message": doc.chat_handoff_text})
    with switched(user):
        conversations.guard()
        visibility.check(doc.contact)
        require("OneChat Message", "create")
        accounts.pick(doc.contact, doc.account)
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
    status, message = "Failed", None
    try:
        finish_media(doc)
        # Permission and window checks occur again after media closure.
        # Unknown send outcomes are not eligible for another send attempt.
        if get_datetime(doc.chat_handoff_until) <= now_datetime():
            raise GraphError("Follow-up request expired.")
        status = "Uncertain"
        message = deliver(doc)
        status = "Sent"
    except Exception:
        # Never log provider responses, caller data, or message body here.
        frappe.db.rollback()
    final = lock(name)
    if final and final.chat_handoff_status == PROCESSING:
        final.chat_handoff_status = status
        final.chat_handoff_message = message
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
