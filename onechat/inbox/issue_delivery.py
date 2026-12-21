"""After-commit delivery for private issue selector controls."""

import json

import frappe
from frappe import _

from onechat.inbox import issue_selector as selector
from onechat.inbox import issue_store as store


def send_selector(contact, account, pending_message, menu):
	"""Send a one-use interactive choice menu after its DB transaction commits."""
	if not isinstance(menu, dict) or menu.get("type") != "list":
		return
	options = menu.get("options")
	if not isinstance(options, list) or not 1 <= len(options) <= 10:
		return
	# Serialize delayed menu delivery with resolution of the anchor issue.
	store.lock_contact(contact, account)
	row = frappe.db.get_value(
		store.MESSAGE,
		pending_message,
		["type", "whatsapp_contact", "whatsapp_account", "issue_conversation", "issue_route_state", "is_reply"],
		as_dict=True,
	)
	if not row or row.type != "Incoming" or (row.whatsapp_contact, row.whatsapp_account) != (contact, account):
		return
	tokens = [choice.get("id") for choice in options if isinstance(choice, dict)]
	if len(tokens) != len(options) or len(set(tokens)) != len(tokens) or not all(
		isinstance(token, str) and selector.TOKEN.fullmatch(token) for token in tokens
	):
		return
	keys = [selector.digest(token) for token in tokens]
	from frappe.utils import get_datetime, now_datetime

	choices = frappe.get_all(
		selector.DOCTYPE,
		filters={"record_key": ["in", keys]},
		fields=["record_key", "contact", "account", "pending_message", "state", "expires_at", "navigation"],
	)
	if {choice.record_key for choice in choices} != set(keys) or any(
		(choice.contact, choice.account, choice.pending_message, choice.state)
		!= (contact, account, pending_message, "Pending")
		or get_datetime(choice.expires_at) <= now_datetime()
		for choice in choices
	):
		return
	navigation = {bool(getattr(choice, "navigation", False)) for choice in choices}
	if len(navigation) != 1 or not selector.anchor_valid(row, contact, account, navigation.pop()):
		return
	from onechat.inbox import contact_accounts, issue_security

	window = next((x for x in contact_accounts.rows_of(contact) if x.account == account), None)
	if not window or not contact_accounts.window_open(window) or not issue_security.managed(contact):
		return
	account_row = frappe.db.get_value("OneChat Account", account, ["status", "channel"], as_dict=True)
	contact_row = frappe.db.get_value(store.CONTACT, contact, ["mobile_no", "disable"], as_dict=True)
	if (
		not account_row
		or account_row.status != "Active"
		or account_row.channel != "WhatsApp"
		or not contact_row
		or contact_row.disable
		or not contact_row.mobile_no
	):
		return
	doc = frappe.get_doc({
		"doctype": store.MESSAGE,
		"type": "Outgoing",
		"message_type": "Manual",
		"source": "Bot",
		"content_type": "interactive",
		"whatsapp_contact": contact,
		"whatsapp_account": account,
		"to": contact_row.mobile_no,
		"message": _("Is this about an existing conversation, or would you like to start a new one?"),
		"buttons": json.dumps(menu),
		"reference_doctype": store.MESSAGE,
		"reference_name": pending_message,
		"issue_route_state": "Control",
	})
	doc.flags.onechat_issue_control_writer = True
	doc.insert(ignore_permissions=True)
	if doc.status != "Success" or not doc.message_id:
		frappe.log_error(title="OneChat issue selector delivery", message="Provider did not confirm the selector message.")
