"""Exact issue/account CSAT, independently of chat routing and SLA clocks."""
import hashlib
import json
import re
import secrets

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

from onechat.inbox import contact_accounts, issue_store as store, service

TOKEN = re.compile(r"csat_i_([0-9a-f]{32})_([123])\Z")
FIELDS = ["name", "contact", "whatsapp_account", "status", "issue_access_state",
    "csat_score", "csat_asked_at", "csat_delivery_state", "csat_token_hash",
    "csat_message", "csat_reply_message", "issue_purged_at"]


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def reply_id(doc):
    if doc.get("type") != "Incoming" or doc.get("content_type") != "button":
        return ""
    try:
        value = json.loads(doc.get("buttons") or "{}").get("reply_id")
        return value if isinstance(value, str) else ""
    except (ValueError, AttributeError, TypeError):
        return ""


def verified(row):
    return bool(row and row.status == "Resolved" and row.issue_access_state == "Verified" and not row.get("issue_purged_at"))


def state(name, value, reason=None, **fields):
    frappe.db.set_value(store.ISSUE, name, {
        "csat_delivery_state": value, "csat_delivery_reason": reason, **fields,
    }, update_modified=False)


def queue(issue):
    """Called in the same transaction as the terminal resolution."""
    row = frappe.db.get_value(store.ISSUE, issue, FIELDS, as_dict=True, for_update=True)
    if not verified(row) or row.csat_asked_at or row.csat_delivery_state:
        return
    if not cint(service.settings().get("csat_enabled")):
        state(issue, "Skipped", "survey_disabled")
        return
    state(issue, "Queued", csat_queued_at=now_datetime())
    frappe.enqueue("onechat.inbox.issue_survey.deliver", issue=issue,
        queue="short", enqueue_after_commit=True, timeout=90,
        job_id="onechat-issue-csat-" + issue, deduplicate=True)


def transport(row):
    """Return exact eligible phone and machine-readable skip reason."""
    account = frappe.db.get_value("OneChat Account", row.whatsapp_account,
        ["status", "channel"], as_dict=True)
    contact = frappe.db.get_value(store.CONTACT, row.contact,
        ["mobile_no", "disable", "opted_out"], as_dict=True)
    if not account or account.status != "Active" or account.channel != "WhatsApp":
        return None, "account_not_active_whatsapp"
    if not contact or contact.disable or not contact.mobile_no:
        return None, "contact_unavailable"
    if contact.opted_out:
        return None, "contact_opted_out"
    window = next((x for x in contact_accounts.rows_of(row.contact) if x.account == row.whatsapp_account), None)
    if not window or not contact_accounts.window_open(window):
        return None, "reply_window_closed"
    return contact.mobile_no, None


def payload(row, phone, text, kind, buttons=None):
    return {"doctype": store.MESSAGE, "type": "Outgoing", "message_type": "Manual",
        "source": "Auto reply", "to": phone, "content_type": kind, "message": text,
        "buttons": json.dumps(buttons) if buttons else None, "whatsapp_contact": row.contact,
        "whatsapp_account": row.whatsapp_account, "issue_conversation": row.name,
        "issue_route_state": "Linked", "reference_doctype": store.ISSUE, "reference_name": row.name}


def validate_writer(doc):
    """Narrow exception for a verified closed issue's survey or feedback ack."""
    row = frappe.db.get_value(store.ISSUE, doc.get("issue_conversation"), FIELDS, as_dict=True)
    if (not verified(row) or doc.get("type") != "Outgoing" or doc.get("source") != "Auto reply"
        or doc.get("issue_route_state") != "Linked" or doc.get("reference_doctype") != store.ISSUE
        or doc.get("reference_name") != row.name or (doc.get("whatsapp_contact"), doc.get("whatsapp_account")) != (row.contact, row.whatsapp_account)):
        store.deny()
    phone, _reason = transport(row)
    if not phone or doc.get("to") != phone:
        store.deny()
    if doc.get("content_type") == "interactive" and row.csat_delivery_state == "Sending":
        try:
            buttons = json.loads(doc.get("buttons"))
            matches = [TOKEN.fullmatch(x["id"]) for x in buttons]
        except (TypeError, ValueError, KeyError):
            store.deny()
        if (len(matches) != 3 or not all(matches)
            or {m.group(2) for m in matches} != {"1", "2", "3"}
            or any(digest(m.group(1)) != row.csat_token_hash for m in matches)):
            store.deny()
        return
    if (doc.get("content_type") == "text" and row.csat_score and row.csat_reply_message
        and doc.get("message") == _("Thank you for your feedback!")):
        return
    store.deny()


def deliver(issue):
    """Reserve once before the external call; uncertain sends never auto-retry."""
    row = frappe.db.get_value(store.ISSUE, issue, FIELDS, as_dict=True)
    if not verified(row) or row.csat_delivery_state != "Queued":
        return
    try:
        store.lock_contact(row.contact, row.whatsapp_account)
    except frappe.PermissionError:
        state(issue, "Skipped", "contact_unavailable")
        return
    row = frappe.db.get_value(store.ISSUE, issue, FIELDS, as_dict=True, for_update=True)
    if not verified(row) or row.csat_delivery_state != "Queued":
        return
    phone, reason = transport(row)
    if not cint(service.settings().get("csat_enabled")):
        reason = "survey_disabled"
    if reason:
        state(issue, "Skipped", reason)
        return
    nonce = secrets.token_hex(16)
    state(issue, "Sending", csat_token_hash=digest(nonce))
    # This job owns its transaction. Persist the claim before the provider call
    # so an uncertain crash cannot issue a second survey on job redelivery.
    frappe.db.commit()
    try:
        store.lock_contact(row.contact, row.whatsapp_account)
    except frappe.PermissionError:
        state(issue, "Skipped", "contact_unavailable")
        return
    row = frappe.db.get_value(store.ISSUE, issue, FIELDS, as_dict=True, for_update=True)
    if not verified(row) or row.csat_delivery_state != "Sending" or row.csat_token_hash != digest(nonce):
        return
    phone, reason = transport(row)
    if reason:
        state(issue, "Skipped", reason)
        return
    buttons = [{"id": f"csat_i_{nonce}_{score}", "title": f"{service.RATING_ICONS[score]} {_(label)}"} for score, label in service.RATINGS]
    try:
        doc = frappe.get_doc(payload(row, phone,
            service.settings().get("csat_message") or _("How did we do today? Tap a rating below."),
            "interactive", buttons))
        doc.flags.onechat_issue_survey_writer = True
        doc.flags.onechat_survey = True
        doc.insert(ignore_permissions=True)
        if doc.status != "Success" or not doc.message_id:
            state(issue, "Uncertain", "provider_not_confirmed")
            return
        state(issue, "Sent", csat_asked_at=now_datetime(), csat_message=doc.name)
        from onechat.inbox import issue_events
        issue_events.publish(issue)
    except Exception:
        frappe.db.rollback()
        state(issue, "Uncertain", "send_failed_or_unconfirmed")
        frappe.logger("onechat").warning("Issue survey send failed or was not confirmed")


def control(doc):
    frappe.db.set_value(store.MESSAGE, doc.name, "issue_route_state", "Control", update_modified=False)
    doc.issue_route_state = "Control"
    doc.flags.onechat_survey = True


def consume(doc, contact, account):
    """Consume reserved rating callbacks before any issue selection or flow.

    Unknown, replayed, expired and legacy ambiguous controls never start chats.
    """
    token = reply_id(doc)
    if not token.startswith(service.SURVEY_PREFIX):
        return False
    control(doc)
    match = TOKEN.fullmatch(token)
    if not match:
        return True
    store.lock_contact(contact, account)
    row = frappe.db.get_value(store.ISSUE, {"contact": contact, "whatsapp_account": account,
        "csat_token_hash": digest(match.group(1))}, FIELDS, as_dict=True, for_update=True)
    if (not verified(row) or row.csat_delivery_state != "Sent" or row.csat_score
        or not row.csat_asked_at or get_datetime(row.csat_asked_at) < add_to_date(now_datetime(), hours=-service.SURVEY_WINDOW_HOURS)
        or not row.csat_message):
        return True
    prompt = frappe.db.get_value(store.MESSAGE, row.csat_message,
        ["type", "content_type", "source", "message_id", "issue_conversation", "issue_route_state", "whatsapp_contact", "whatsapp_account", "buttons"], as_dict=True)
    if (not prompt or (prompt.type, prompt.content_type, prompt.source, prompt.issue_conversation,
        prompt.issue_route_state, prompt.whatsapp_contact, prompt.whatsapp_account) !=
        ("Outgoing", "interactive", "Auto reply", row.name, "Linked", contact, account)):
        return True
    if doc.get("reply_to_message_id") and doc.get("reply_to_message_id") != prompt.message_id:
        return True
    try:
        if token not in {x["id"] for x in json.loads(prompt.buttons)}:
            return True
    except (TypeError, ValueError, KeyError):
        return True
    frappe.db.set_value(store.MESSAGE, doc.name, {"issue_route_state": "Linked", "issue_conversation": row.name}, update_modified=False)
    doc.update({"issue_route_state": "Linked", "issue_conversation": row.name})
    frappe.db.set_value(store.ISSUE, row.name, {"csat_score": int(match.group(2)), "csat_at": now_datetime(),
        "csat_reply_message": doc.name}, update_modified=False)
    from onechat.inbox import issue_events
    issue_events.publish(row.name)
    frappe.enqueue("onechat.inbox.issue_survey.thank", issue=row.name, queue="short", enqueue_after_commit=True,
        job_id="onechat-issue-csat-thanks-" + row.name, deduplicate=True, timeout=60)
    return True


def thank(issue):
    row = frappe.db.get_value(store.ISSUE, issue, FIELDS, as_dict=True)
    if not verified(row) or not row.csat_score or not row.csat_reply_message:
        return
    store.lock_contact(row.contact, row.whatsapp_account)
    row = frappe.db.get_value(store.ISSUE, issue, FIELDS, as_dict=True, for_update=True)
    if not verified(row) or not row.csat_score or not row.csat_reply_message:
        return
    phone, _reason = transport(row)
    if not phone:
        return
    # The callback is recorded once; deduplicate a manual job replay as well.
    if frappe.db.exists(store.MESSAGE, {"issue_conversation": row.name,
        "whatsapp_contact": row.contact, "whatsapp_account": row.whatsapp_account,
        "type": "Outgoing", "source": "Auto reply", "content_type": "text",
        "message": _("Thank you for your feedback!") }):
        return
    doc = frappe.get_doc(payload(row, phone, _("Thank you for your feedback!"), "text"))
    doc.flags.onechat_issue_survey_writer = True
    doc.flags.onechat_survey = True
    doc.insert(ignore_permissions=True)
    from onechat.inbox import issue_events
    issue_events.publish(issue)
