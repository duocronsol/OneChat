"""Configurable, allowlisted actions. Never execute administrator-supplied code."""
import hashlib
from html import escape
from uuid import UUID

import frappe
from frappe import _
from frappe.utils import validate_email_address

from onechat.inbox import conversations, visibility
from onechat.inbox.action_contract import ActionError, ActionField, ActionSpec
from onechat.integrations import helpdesk, projects, ticket_links
from onechat import integrations
from onechat.workspace.session import can, require, require_admin, require_app_user

CONFIG = "OneChat Conversation Action"
LOG = "OneChat Action Log"
SPECS = {
	"add_internal_note": ActionSpec("add_internal_note", "Add internal note", (ActionField("content", "Note"),)),
	"view_ticket_status": ActionSpec("view_ticket_status", "View ticket status", (ActionField("ticket", "Ticket ID", max_length=140),)),
	"create_helpdesk_ticket": ActionSpec(
		"create_helpdesk_ticket", "Create Helpdesk ticket",
		(ActionField("customer", "Helpdesk customer ID", max_length=140), ActionField("subject", "Subject", max_length=140), ActionField("description", "Description")),
	),
	"update_ticket_status": ActionSpec("update_ticket_status", "Update Helpdesk ticket status",
		(ActionField("ticket", "Ticket ID", max_length=140), ActionField("status", "Status", max_length=140))),
	"update_ticket_priority": ActionSpec("update_ticket_priority", "Update Helpdesk ticket priority",
		(ActionField("ticket", "Ticket ID", max_length=140), ActionField("priority", "Priority", max_length=140))),
	"add_ticket_note": ActionSpec("add_ticket_note", "Add internal Helpdesk note",
		(ActionField("ticket", "Ticket ID", max_length=140), ActionField("content", "Internal note"))),
	"view_project_status": ActionSpec("view_project_status", "View project status", (ActionField("project", "Project ID", max_length=140),)),
	"view_task_status": ActionSpec("view_task_status", "View task status", (ActionField("task", "Task ID", max_length=140),)),
	"create_project_task": ActionSpec("create_project_task", "Create project task", (
		ActionField("project", "Project ID", max_length=140), ActionField("subject", "Subject", max_length=140), ActionField("description", "Description"))),
	"update_task_status": ActionSpec("update_task_status", "Update task status", (
		ActionField("task", "Task ID", max_length=140), ActionField("status", "Status", max_length=140))),
	"link_helpdesk_ticket": ActionSpec("link_helpdesk_ticket", "Link Helpdesk ticket to chat", (ActionField("ticket", "Ticket ID", max_length=140),)),
	"reply_helpdesk_ticket": ActionSpec("reply_helpdesk_ticket", "Reply to Helpdesk ticket (may send email)", (
		ActionField("ticket", "Ticket ID", max_length=140), ActionField("content", "Reply"), ActionField("confirm", "Type SEND to confirm", max_length=4))),
	"send_call_invitation": ActionSpec("send_call_invitation", "Send WhatsApp call invitation", (
		ActionField("message", "Invitation text", max_length=1024), ActionField("confirm", "Type SEND to confirm", max_length=4))),
}


def scope(contact):
	require_app_user()
	conversations.guard()
	if not contact or not frappe.db.exists("OneChat Contact", contact):
		frappe.throw(_("Conversation not found."))
	visibility.check(contact)


def permitted(key, role):
	if key not in SPECS:
		return False
	if role and role not in frappe.get_roles():
		return False
	if key == "add_internal_note":
		return can("OneChat Note", "create")
	if key == "send_call_invitation":
		from onechat.calling.ledger import enabled
		return enabled() and can("OneChat Message", "create")
	if key in ("view_project_status", "view_task_status", "create_project_task", "update_task_status"):
		if not projects.ready() or not can("Project", "read"):
			return False
		if key == "view_project_status":
			return True
		if key == "create_project_task":
			return can("Task", "create")
		return can("Task", "read") and (key != "update_task_status" or can("Task", "write"))
	if not integrations.find("helpdesk") or not can("HD Ticket", "read"):
		return False
	if key == "create_helpdesk_ticket":
		return can("HD Ticket", "create")
	if key == "link_helpdesk_ticket":
		return can("OneChat Contact", "write")
	if key in ("update_ticket_status", "update_ticket_priority", "add_ticket_note", "reply_helpdesk_ticket"):
		return can("HD Ticket", "write")
	return True


def configs():
	# Administrative configuration only; do not return role or handler internals.
	return frappe.get_all(CONFIG, filters={"enabled": 1}, fields=["action_key", "action_label", "allowed_role"])


READ_ONLY_ISSUE_ACTIONS = {"view_ticket_status", "view_project_status", "view_task_status"}


def issue_scope(issue, key=None):
	from onechat.inbox import issue_store as store, issue_workspace
	user = issue_workspace.guard()
	row = store.read(issue, user)
	if row.issue_access_state != "Verified":
		store.deny()
	if key and key not in READ_ONLY_ISSUE_ACTIONS:
		_, row = issue_workspace._send_guard(issue)
	return row, row.assigned_to == user and row.status != "Resolved"


@frappe.whitelist()
def available(contact: str = "", issue: str | None = None):
	if issue:
		row, may_write = issue_scope(issue)
		contact = row.contact
	else:
		scope(contact)
	from onechat.calling.invite import enabled_for
	from onechat.calling.invitation_tracking import enabled_for as tracking_enabled
	account = row.whatsapp_account if issue else frappe.db.get_value("OneChat Contact", contact, "whatsapp_account")
	return [
		{**SPECS[row.action_key].public(), "label": row.action_label}
		for row in configs() if permitted(row.action_key, row.allowed_role)
		and (not issue or may_write or row.action_key in READ_ONLY_ISSUE_ACTIONS)
		and (row.action_key != "send_call_invitation" or (enabled_for(account) and tracking_enabled(account)))
	]


def request_key(contact, key, actor, request_id):
	try:
		identifier = str(UUID(request_id))
	except (ValueError, TypeError, AttributeError) as exc:
		raise ActionError("Invalid action request ID.") from exc
	return hashlib.sha256(frappe.as_json([contact, key, actor, identifier]).encode()).hexdigest()


def scoped_ticket(contact, ticket_id, write=False):
	ticket = frappe.get_doc("HD Ticket", ticket_id)
	ticket.check_permission("read")
	if ticket.customer not in helpdesk.customer_ids(contact):
		frappe.throw(_("Ticket is not linked to this customer."), frappe.PermissionError)
	if write:
		ticket.check_permission("write")
	return ticket


def ticket_status(contact, data):
	ticket = scoped_ticket(contact, data["ticket"])
	return {"reference": ticket.name, "subject": ticket.subject, "status": ticket.status, "priority": ticket.priority}


def create_ticket(contact, data):
	require("HD Ticket", "create")
	if data["customer"] not in helpdesk.customer_ids(contact):
		frappe.throw(_("Select an authorized Helpdesk customer."), frappe.PermissionError)
	customer = frappe.get_doc("HD Customer", data["customer"])
	customer.check_permission("read")
	if not customer.primary_contact:
		frappe.throw(_("Set the Helpdesk customer's primary contact before creating a ticket."))
	person = frappe.get_doc("Contact", customer.primary_contact)
	person.check_permission("read")
	email = validate_email_address(person.email_id or "", throw=True)
	if not email:
		frappe.throw(_("The customer's primary contact needs a valid email address."))
	ticket = frappe.get_doc({
		"doctype": "HD Ticket",
		"customer": customer.name,
		"contact": person.name,
		"raised_by": email,
		"subject": data["subject"],
		"description": escape(data["description"]).replace("\n", "<br>"),
	})
	ticket.insert()
	if ticket.customer != customer.name:
		frappe.throw(_("Helpdesk changed the customer; the ticket was not created."))
	return {"reference": ticket.name, "status": ticket.status}


def add_note(contact, data):
	note = conversations.save_note(contact=contact, content=data["content"])
	return {"reference": note["name"]}


def update_ticket_field(contact, data, field):
	if field not in ("status", "priority"):
		frappe.throw(_("Unsupported ticket field."))
	ticket = scoped_ticket(contact, data["ticket"], write=True)
	descriptor = frappe.get_meta("HD Ticket").get_field(field)
	value = data[field]
	if descriptor.fieldtype == "Link":
		expected = {"status": "HD Ticket Status", "priority": "HD Ticket Priority"}[field]
		if descriptor.options != expected or not frappe.db.exists(expected, value):
			frappe.throw(_("Select an existing Helpdesk value."))
		if frappe.get_meta(expected).has_field("disabled") and frappe.db.get_value(expected, value, "disabled"):
			frappe.throw(_("The selected value is disabled."))
	elif descriptor.fieldtype == "Select":
		if value not in (descriptor.options or "").splitlines():
			frappe.throw(_("Select an existing Helpdesk value."))
	else:
		frappe.throw(_("Unsupported Helpdesk schema."))
	ticket.set(field, value)
	ticket.save()
	ticket.reload()
	if ticket.get(field) != value:
		frappe.throw(_("Helpdesk did not permit this change."), frappe.PermissionError)
	return {"reference": ticket.name, "status": ticket.status, "priority": ticket.priority}


def add_ticket_note(contact, data):
	ticket = scoped_ticket(contact, data["ticket"], write=True)
	# Use the Helpdesk's own agent-only internal comment implementation.
	if not callable(getattr(ticket, "new_comment", None)):
		frappe.throw(_("This Helpdesk version does not support internal notes here."))
	ticket.new_comment(escape(data["content"]).replace("\n", "<br>"), attachments=[])
	return {"reference": ticket.name, "status": ticket.status}


def send_invitation(contact, data):
	from onechat.calling.invite import send
	return send(contact, data)


def reply_ticket(contact, data):
	if data["confirm"] != "SEND":
		frappe.throw(_("Type SEND to confirm a customer-facing reply."))
	ticket = scoped_ticket(contact, data["ticket"], write=True)
	if not callable(getattr(ticket, "reply_via_agent", None)):
		frappe.throw(_("Installed Helpdesk version does not support this action."))
	# Never allow arbitrary recipients or mail account overrides. Refuse
	# instantaneous email mode, which can send before the audit transaction commits.
	email = validate_email_address(ticket.raised_by or "", throw=True)
	if not email or not callable(getattr(ticket, "instantly_send_email", None)) or ticket.instantly_send_email():
		frappe.throw(_("This action requires a valid ticket requester and queued Helpdesk email."))
	ref = ticket.reply_via_agent(escape(data["content"]).replace("\n", "<br>"), to=email, attachments=[])
	return {"reference": ticket.name, "status": ticket.status, "communication": ref}


HANDLERS = {"add_internal_note": add_note, "view_ticket_status": ticket_status,
	"create_helpdesk_ticket": create_ticket,
	"update_ticket_status": lambda contact, data: update_ticket_field(contact, data, "status"),
	"update_ticket_priority": lambda contact, data: update_ticket_field(contact, data, "priority"),
	"add_ticket_note": add_ticket_note,
	"view_project_status": projects.project_status,
	"view_task_status": projects.task_status,
	"create_project_task": projects.create_task,
	"update_task_status": projects.update_task,
	"link_helpdesk_ticket": lambda contact, data: ticket_links.pin(contact, data["ticket"]),
	"reply_helpdesk_ticket": reply_ticket,
	"send_call_invitation": send_invitation,
}


@frappe.whitelist(methods=["POST"])
def execute(contact: str = "", key: str = "", payload: str = "", request_id: str = "", issue: str | None = None):
	row = None
	if issue:
		row, _ = issue_scope(issue, key)
		contact = row.contact
	else:
		scope(contact)
	config = next((row for row in configs() if row.action_key == key), None)
	if not config or not permitted(key, config.allowed_role):
		frappe.throw(_("This action is not available."), frappe.PermissionError)
	try:
		if not isinstance(payload, str) or len(payload.encode()) > 16000:
			raise ActionError("Action input is too large.")
		data = SPECS[key].validate(frappe.parse_json(payload))
		digest = request_key(issue or contact, key, frappe.session.user, request_id)
	except (ActionError, ValueError, TypeError) as exc:
		frappe.throw(str(exc))
	# The unique request key prevents double submission. Only the server creates
	# audit rows; mutations use the agent's ordinary permissions.
	log = frappe.get_doc({"doctype": LOG, "action_key": key, "contact": contact,
		"actor": frappe.session.user, "request_key": digest, **({"issue_conversation": row.name} if row else {})})
	log.insert(ignore_permissions=True)
	if row and key == "add_internal_note":
		from onechat.inbox.issue_workspace import add_note
		result = {"reference": add_note(row.name, data["content"])["name"]}
	elif row and key == "send_call_invitation":
		if data["confirm"] != "SEND":
			frappe.throw(_("Type SEND to confirm the invitation."))
		from onechat.inbox.issue_workspace import invite_call
		result = invite_call(row.name, data["message"])
	elif row and key == "link_helpdesk_ticket":
		# The action log itself records the exact issue-ticket link. Never
		# mutate contact-global pinned tickets from an issue workspace.
		ticket = scoped_ticket(contact, data["ticket"])
		result = {"reference": ticket.name, "status": ticket.status}
	else:
		# These handlers use explicit ERP document IDs and native document
		# permissions; customer identity is derived from the authorized issue.
		result = HANDLERS[key](contact, data)
	log.result_reference = str(result.get("reference") or "")[:140]
	log.save(ignore_permissions=True)
	return result


def admin_guard():
	require_app_user()
	require_admin()


@frappe.whitelist()
def settings():
	admin_guard()
	rows = frappe.get_list(CONFIG, fields=["action_key", "action_label", "enabled", "allowed_role"], limit_page_length=100)
	by_key = {row.action_key: row for row in rows}
	return [
		{"key": key, "default_label": spec.label, "label": by_key[key].action_label if key in by_key else spec.label,
		 "enabled": bool(by_key[key].enabled) if key in by_key else False,
		 "role": (by_key[key].allowed_role or "") if key in by_key else ""}
		for key, spec in SPECS.items()
	]


@frappe.whitelist(methods=["POST"])
def save_setting(key: str, label: str, enabled: int, role: str = ""):
	admin_guard()
	if key not in SPECS or not label.strip() or len(label.strip()) > 140:
		frappe.throw(_("Invalid action configuration."))
	if role and not frappe.db.exists("Role", role):
		frappe.throw(_("Select a valid role."))
	if enabled not in (0, 1):
		frappe.throw(_("Invalid enabled value."))
	name = frappe.db.get_value(CONFIG, {"action_key": key}, "name")
	doc = frappe.get_doc(CONFIG, name) if name else frappe.new_doc(CONFIG)
	doc.action_key = key
	doc.action_label = label.strip()
	doc.enabled = enabled
	doc.allowed_role = role or None
	doc.save()
	return settings()
