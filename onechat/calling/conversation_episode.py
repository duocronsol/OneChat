"""Link a verified matched inbound call to the native conversation episode.

Receipt/voice preparation does not wait for Inbox bookkeeping. The signed
ledger row is authoritative; jobs receive only its deterministic name.
No synthetic messages, message counters, message windows or SLA effects.
"""
import frappe
from frappe.utils import get_datetime

from onechat.calling import ledger

CONTACT = "OneChat Contact"
CONVERSATION = "OneChat Conversation"


def schedule(doc, name):
    if not isinstance(getattr(doc, "contact", None), str) or not doc.contact or getattr(doc, "conversation", None):
        return
    def enqueue_projection():
        # Frappe's deduplication/queue capacity checks themselves use Redis.
        # Keep this optional projection outside the receipt transaction and
        # do not let an unavailable Inbox queue mask a committed call.
        try:
            frappe.enqueue("onechat.calling.conversation_episode.attach", name=name,
                queue="short", timeout=30,
                job_id="onechat-call-conversation-" + name, deduplicate=True)
        except Exception:
            return
    frappe.db.after_commit.add(enqueue_projection)


def attach(name):
    """Internal after-commit job. The contact lock serializes with chat updates.

    Do not reopen a conversation resolved after this call began. A delayed
    worker must not silently undo an agent's later resolution.
    """
    doc = ledger.lock(name)
    if not doc or doc.conversation or not doc.contact:
        return
    # Old queued projection jobs must not write a call still awaiting media.
    if getattr(doc, "status", None) == "Ringing" and not getattr(doc, "prepared", False):
        return
    contact = frappe.db.get_value(CONTACT, doc.contact,
        ["name", "channel", "whatsapp_account", "disable", "assigned_to",
         "team", "conversation_status", "resolved_at"], as_dict=True, for_update=True)
    if not contact or contact.disable or contact.channel != "WhatsApp" or contact.whatsapp_account != doc.account:
        return
    # Managed contacts may have multiple independently owned issues.
    # Only a correlated, scoped invitation can bind a managed call; never
    # select the latest issue or mutate the contact-wide legacy state.
    from onechat.inbox import issue_security
    if issue_security.managed(doc.contact):
        return None
    from onechat.calling.voice_issue import may_begin
    if getattr(doc, "unified_flow", None) and may_begin(doc):
        return None  # explicit voice conversation actions own fresh issue binding
    started = get_datetime(doc.started_at or doc.creation)
    resolved_later = bool(contact.conversation_status == "Resolved" and contact.resolved_at
                          and get_datetime(contact.resolved_at) >= started)
    if resolved_later:
        episode = frappe.db.get_value(CONVERSATION,
            {"contact": doc.contact, "status": "Resolved", "opened_at": ["<=", started],
             "resolved_at": [">=", started]}, "name", order_by="opened_at desc", for_update=True)
        if not episode:
            return
    else:
        episode = frappe.db.get_value(CONVERSATION, {"contact": doc.contact, "status": "Open"},
            "name", order_by="opened_at desc", for_update=True)
        if not episode:
            row = frappe.get_doc({"doctype": CONVERSATION, "contact": doc.contact,
                "status": "Open", "whatsapp_account": doc.account, "opened_at": started,
                "assigned_to": contact.assigned_to, "team": contact.team})
            row.insert(ignore_permissions=True)
            episode = row.name
        if contact.conversation_status == "Resolved":
            # A new inbound call is new work. Never change the existing
            # owner/team or clear snooze/read state by implicit policy.
            frappe.db.set_value(CONTACT, doc.contact,
                {"conversation_status": "Open", "resolved_at": None, "resolved_by": None},
                update_modified=False)
    frappe.db.set_value(ledger.CALL, name, "conversation", episode, update_modified=False)
    return episode
