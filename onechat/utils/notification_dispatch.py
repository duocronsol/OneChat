"""Commit-gated plain document notifications.

Render at the actual event so before/after event semantics are preserved.
RQ job args contain only the rendered notification and recipient list, not a
complete invoice or credentials. Worker never retries an uncertain send.
This is not a durable exactly-once outbox.
"""
import frappe
from frappe.utils.safe_exec import get_safe_globals


def enqueue_plain(rule, doc, event):
    if rule.disabled:
        return
    if rule.condition and not frappe.safe_eval(rule.condition, get_safe_globals(), dict(doc=doc.as_dict())):
        return
    numbers, body = rule.render_plain_message(doc)
    if not numbers or not body:
        return
    # Prevent repeated invocation of the same rule/event on this document
    # object. Independent saves may legitimately trigger another notification.
    seen = doc.flags.get("onechat_plain_notification_events")
    if not isinstance(seen, set):
        seen = set()
        doc.flags.onechat_plain_notification_events = seen
    key = (rule.name, event, str(doc.get("modified") or ""))
    if key in seen:
        return
    frappe.enqueue("onechat.utils.notification_dispatch.deliver_plain",
                   queue="short", timeout=180, enqueue_after_commit=True,
                   rule_name=rule.name, numbers=numbers, body=body)
    seen.add(key)


def deliver_plain(rule_name, numbers, body):
    from onechat.utils.notification_text import recipients
    rule = frappe.get_doc("WhatsApp Notification", rule_name)
    if rule.disabled or not rule.send_plain_message:
        return
    for number in recipients(numbers):
        rule.notify_text(number, body)
