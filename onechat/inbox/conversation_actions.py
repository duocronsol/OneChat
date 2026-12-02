"""Configurable, allowlisted actions. Never execute administrator-supplied code."""
import hashlib
from html import escape
from uuid import UUID

import frappe
from frappe import _
from frappe.utils import validate_email_address

from onechat.inbox import conversations, visibility
from onechat.inbox.action_contract import ActionError, ActionField, ActionSpec
from onechat.integrations import helpdesk
from onechat import integrations
from onechat.workspace.session import can, require, require_app_user

CONFIG = "OneChat Conversation Action"
LOG = "OneChat Action Log"
SPECS = {
	"add_internal_note": ActionSpec("add_internal_note", "Add internal note", (ActionField("content", "Note"),)),
	"view_ticket_status": ActionSpec("view_ticket_status", "View ticket status", (ActionField("ticket", "Ticket ID", max_length=140),)),
	"create_helpdesk_ticket": ActionSpec(
		"create_helpdesk_ticket", "Create Helpdesk ticket",
		(ActionField("customer", "Helpdesk customer ID", max_length=140), ActionField("subject", "Subject", max_length=140), ActionField("description", "Description")),
	),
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
	if not integrations.find("helpdesk") or not can("HD Ticket", "read"):
		return False
	return key != "create_helpdesk_ticket" or can("HD Ticket", "create")


def configs():
	# Administrative configuration only; do not return role or handler internals.
	return frappe.get_all(CONFIG, filters={"enabled": 1}, fields=["action_key", "action_label", "allowed_role"])


@frappe.whitelist()
def available(contact: str):
	scope(contact)
	return [
		{**SPECS[row.action_key].public(), "label": row.action_label}
		for row in configs() if permitted(row.action_key, row.allowed_role)
	]


def request_key(contact, key, actor, request_id):
	try:
		identifier = str(UUID(request_id))
	except (ValueError, TypeError, AttributeError) as exc:
		raise ActionError("Invalid action request ID.") from exc
	return hashlib.sha256(frappe.as_json([contact, key, actor, identifier]).encode()).hexdigest()


def ticket_status(contact, data):
	ticket = frappe.get_doc("HD Ticket", data["ticket"])
	ticket.check_permission("read")
	if ticket.customer not in helpdesk.customer_ids(contact):
		frappe.throw(_("Ticket is not linked to this customer."), frappe.PermissionError)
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


HANDLERS = {"add_internal_note": add_note, "view_ticket_status": ticket_status, "create_helpdesk_ticket": create_ticket}


@frappe.whitelist(methods=["POST"])
def execute(contact: str, key: str, payload: str, request_id: str):
	scope(contact)
	config = next((row for row in configs() if row.action_key == key), None)
	if not config or not permitted(key, config.allowed_role):
		frappe.throw(_("This action is not available."), frappe.PermissionError)
	try:
		if len(payload.encode()) > 16000:
			raise ActionError("Action input is too large.")
		data = SPECS[key].validate(frappe.parse_json(payload))
		digest = request_key(contact, key, frappe.session.user, request_id)
	except (ActionError, ValueError, TypeError) as exc:
		frappe.throw(str(exc))
	# The unique request key prevents double submission. Only the server creates
	# audit rows; mutations use the agent's ordinary permissions.
	log = frappe.get_doc({"doctype": LOG, "action_key": key, "contact": contact,
		"actor": frappe.session.user, "request_key": digest})
	log.insert(ignore_permissions=True)
	result = HANDLERS[key](contact, data)
	log.result_reference = str(result.get("reference") or "")[:140]
	log.save(ignore_permissions=True)
	return result
