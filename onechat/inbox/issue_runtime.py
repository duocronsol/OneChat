"""Issue-scoped SLA clocks, follow-ups and owner notifications.

These services are called only after an authenticated issue is linked. Never
derive the recipient or answer frontier from a contact's other conversations.
"""
import frappe
from frappe import _
from frappe.utils import cint, get_datetime, now_datetime, time_diff_in_seconds

from onechat.inbox import issue_store as store, service

REMINDER = "OneChat Reminder"


def incoming(name, at, content_type):
	if content_type in service.NO_REPLY_NEEDED:
		return
	row = frappe.db.get_value(store.ISSUE, name, ["issue_sla_due_at", "issue_snoozed_until"], as_dict=True, for_update=True)
	if not row:
		return
	values = {}
	if row.issue_snoozed_until:
		values["issue_snoozed_until"] = None
	try:
		config = service.settings()
		if cint(config.get("sla_enabled")) and not row.issue_sla_due_at:
			values.update(issue_sla_due_at=service.due_time(config, at), issue_sla_breached=0)
	except Exception:
		# A misconfigured optional SLA must not hold authenticated chat ingress.
		frappe.log_error(title="OneChat issue SLA configuration")
	if values:
		frappe.db.set_value(store.ISSUE, name, values, update_modified=False)


def rebuild_clock(name, contact, account):
	"""Recompute the unanswered frontier after an explicit history split."""
	scope = {"issue_conversation": name, "whatsapp_contact": contact,
		"whatsapp_account": account, "issue_route_state": "Linked"}
	last_reply = frappe.db.get_value(store.MESSAGE, {**scope, "type": "Outgoing",
		"source": ["in", list(service.ANSWERS)], "status": ["in", ["Success", "Sent", "Delivered", "Read"]],
		"content_type": ["!=", "reaction"]}, "creation", order_by="creation desc,name desc")
	filters = {**scope, "type": "Incoming", "content_type": ["not in", list(service.NO_REPLY_NEEDED)]}
	if last_reply:
		filters["creation"] = [">", last_reply]
	first = frappe.db.get_value(store.MESSAGE, filters, "creation", order_by="creation asc,name asc")
	values = {"issue_sla_due_at": None, "issue_sla_breached": 0}
	try:
		config = service.settings()
		if first and cint(config.get("sla_enabled")):
			values["issue_sla_due_at"] = service.due_time(config, first)
	except Exception:
		frappe.log_error(title="OneChat issue SLA configuration")
	frappe.db.set_value(store.ISSUE, name, values, update_modified=False)


def response_job(message_name):
	"""After-commit job prevents message-row/contact-lock inversion."""
	doc = frappe.db.get_value(store.MESSAGE, message_name, ["name", "type", "source", "status",
		"content_type", "creation", "owner", "issue_conversation", "issue_route_state",
		"whatsapp_contact", "whatsapp_account"], as_dict=True)
	if not doc or doc.issue_route_state != "Linked":
		return
	row = frappe.db.get_value(store.ISSUE, doc.issue_conversation, store.FIELDS, as_dict=True)
	if row and (row.contact, row.whatsapp_account) == (doc.whatsapp_contact, doc.whatsapp_account):
		response(doc, row)


def response(doc, row):
	if (doc.get("type") != "Outgoing" or doc.get("source") not in service.ANSWERS
		or doc.get("content_type") == "reaction" or (doc.get("status") or "").lower() not in ("success", "sent", "delivered", "read")):
		return
	store.lock_contact(row.contact, row.whatsapp_account)
	row = frappe.db.get_value(store.ISSUE, row.name,
		["name", "contact", "whatsapp_account", "issue_access_state", "opened_at", "first_response_at",
		"issue_sla_due_at", "issue_sla_breached", "assigned_to"], as_dict=True, for_update=True)
	if not row or row.issue_access_state != "Verified":
		return
	if (row.contact, row.whatsapp_account) != (doc.get("whatsapp_contact"), doc.get("whatsapp_account")):
		return
	values = {}
	# A delivery receipt for an older reply must not stop a newer SLA clock.
	latest_incoming = frappe.db.get_value(store.MESSAGE, {"issue_conversation": row.name,
		"whatsapp_contact": row.contact, "whatsapp_account": row.whatsapp_account,
		"issue_route_state": "Linked", "type": "Incoming", "content_type": ["not in", list(service.NO_REPLY_NEEDED)]},
		"creation", order_by="creation desc,name desc")
	if latest_incoming and get_datetime(doc.creation) >= get_datetime(latest_incoming):
		values.update(issue_sla_due_at=None, issue_sla_breached=0)
	if not row.first_response_at and row.opened_at and get_datetime(doc.creation) >= get_datetime(row.opened_at):
		values.update(first_response_at=doc.creation, first_response_by=doc.owner if doc.source == "Agent" else None,
			response_seconds=max(0, int(time_diff_in_seconds(doc.creation, row.opened_at))))
	if values:
		frappe.db.set_value(store.ISSUE, row.name, values, update_modified=False)
		if row.assigned_to and store.allowed(row, row.assigned_to, alert=True):
			frappe.publish_realtime("onechat_issue_message", {"issue": row.name}, user=row.assigned_to, after_commit=True)


def alert(row, user, kind):
	if not store.allowed(row, user, alert=True):
		return False
	# Generic notification text stays harmless even in the event of a stale
	# client cache. The click and feed independently recheck issue ownership.
	text = _("A conversation reply is overdue.") if kind == "sla" else _("A conversation follow-up is due.")
	frappe.get_doc({"doctype": "Notification Log", "subject": text,
		"for_user": user, "type": "Alert", "document_type": store.ISSUE,
		"document_name": row.name}).insert(ignore_permissions=True)
	frappe.publish_realtime("onechat_issue_reminder", {"issue": row.name, "kind": kind}, user=user, after_commit=True)
	return True


def run_reminder(candidate, now):
	issue = frappe.db.get_value(store.ISSUE, candidate.issue_conversation, store.FIELDS, as_dict=True)
	if not issue or issue.contact != candidate.contact:
		frappe.db.set_value(REMINDER, candidate.name, "status", "Skipped", update_modified=False)
		return
	store.lock_contact(issue.contact, issue.whatsapp_account)
	row = frappe.db.get_value(store.ISSUE, issue.name, store.FIELDS, as_dict=True, for_update=True)
	reminder = frappe.db.get_value(REMINDER, candidate.name,
		["name", "contact", "issue_conversation", "user", "status", "remind_at", "creation", "only_if_no_reply"],
		as_dict=True, for_update=True)
	if not reminder or reminder.status != "Pending" or get_datetime(reminder.remind_at) > now:
		return
	# A transfer cancels the old owner's personal reminder; never send it
	# to the former owner or silently transfer their private note.
	if not row or row.status == "Resolved" or reminder.issue_conversation != row.name or reminder.contact != row.contact or not store.allowed(row, reminder.user, alert=True):
		sent = False
	elif cint(reminder.only_if_no_reply) and frappe.db.exists(store.MESSAGE, {
		"issue_conversation": row.name, "whatsapp_contact": row.contact, "whatsapp_account": row.whatsapp_account,
		"issue_route_state": "Linked", "type": "Incoming", "content_type": ["!=", "reaction"],
		"creation": [">", reminder.creation],
	}):
		sent = False
	else:
		sent = alert(row, reminder.user, "reminder")
	frappe.db.set_value(REMINDER, reminder.name,
		{"status": "Sent" if sent else "Skipped", "sent_at": now if sent else None}, update_modified=False)


def run():
	"""Minute scheduler: scope overdue work exactly and release locks per row."""
	if not cint(service.settings().get("sla_enabled")):
		return
	now = now_datetime()
	for candidate in frappe.get_all(store.ISSUE, filters={"issue_access_state": "Verified",
		"status": ["in", ["Open", "Pending"]], "assigned_to": ["is", "set"], "issue_sla_due_at": ["<=", now], "issue_sla_breached": 0},
		fields=["name", "contact", "whatsapp_account"], order_by="issue_sla_due_at asc", limit_page_length=100):
		try:
			store.lock_contact(candidate.contact, candidate.whatsapp_account)
			row = frappe.db.get_value(store.ISSUE, candidate.name, store.FIELDS + ["issue_sla_breached"],
				as_dict=True, for_update=True)
			if (row and row.issue_access_state == "Verified" and row.status in ("Open", "Pending")
				and row.issue_sla_due_at and get_datetime(row.issue_sla_due_at) <= now and not row.issue_sla_breached
				and row.assigned_to and alert(row, row.assigned_to, "sla")):
				frappe.db.set_value(store.ISSUE, row.name, "issue_sla_breached", 1, update_modified=False)
			frappe.db.commit()  # per issue, avoid holding contact locks across the sweep
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title="OneChat issue SLA")
