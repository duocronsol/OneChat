"""Customer-initiated WhatsApp call invitation, sent through the existing message ledger.

The voice_call format follows Whatomate's interactive-button contract at
f341507f and WhatsApp calling CTA documentation. This is not outbound calling.
"""
import re

import frappe
from frappe import _
from onechat.calling.ledger import account_enabled
from onechat.inbox import accounts, contact_accounts, conversations, visibility
from onechat.workspace.session import require


def enabled_for(account):
	from onechat.calling.settings import feature
	from onechat.calling.ledger import account_enabled
	return bool(account_enabled(account) and feature(account,"voice_cta"))


def payload(body, spec):
	if not isinstance(body, str) or not body.strip() or len(body) > 1024 or not isinstance(spec, dict):
		raise ValueError("Invalid call invitation text.")
	button = spec.get("button") or "Call now"
	ttl = spec.get("ttl_minutes", 15)
	if not isinstance(button, str) or not button.strip() or len(button) > 20 or type(ttl) is not int or not 1 <= ttl <= 1440:
		raise ValueError("Invalid call invitation button.")
	params = {"display_text": button, "ttl_minutes": ttl}
	if "payload" in spec:
		from onechat.calling.invitation_tracking import valid_payload
		if not valid_payload(spec["payload"]):
			raise ValueError("Invalid call invitation correlation.")
		params["payload"] = spec["payload"]
	return {"type": "voice_call", "body": {"text": body}, "action": {
		"name": "voice_call", "parameters": params}}


def validate_message(doc):
	from onechat.workspace import numbers
	contact = doc.reference_name if doc.reference_doctype == "OneChat Contact" else None
	if not contact or not enabled_for(doc.whatsapp_account):
		frappe.throw(_("Calling invitations are not enabled for this conversation."))
	conversations.guard()
	require("OneChat Message", "create")
	visibility.check(contact)
	row = frappe.get_doc("OneChat Contact", contact)
	if (row.disable or row.channel != "WhatsApp" or row.whatsapp_account != doc.whatsapp_account
		or not re.fullmatch(r"[0-9]{7,15}", row.wa_number or "") or row.wa_number != conversations.digits(doc.to)):
		frappe.throw(_("Use the exact conversation's WhatsApp number and account."))
	accounts.pick(contact, doc.whatsapp_account)
	if doc.whatsapp_account in numbers.hidden():
		frappe.throw(_("This account is hidden."), frappe.PermissionError)
	window = next((r for r in contact_accounts.rows_of(contact) if r.account == doc.whatsapp_account), None)
	if not window or not contact_accounts.window_open(window):
		frappe.throw(_("The WhatsApp reply window is closed. Use an approved template."))
	if row.get("opted_out"):
		frappe.throw(_("This contact has opted out."))


def send(contact, data):
	if data["confirm"] != "SEND":
		frappe.throw(_("Type SEND to confirm a WhatsApp call invitation."))
	row = frappe.get_doc("OneChat Contact", contact)
	if not enabled_for(row.whatsapp_account):
		frappe.throw(_("Calling invitations are not enabled for this account."))
	# Reuse message creation, send, receipt and conversation rendering. The
	# normal document hook performs the provider request; no separate inbox.
	doc = frappe.get_doc({"doctype": "OneChat Message", "type": "Outgoing",
		"message_type": "Manual", "source": "Agent", "content_type": "interactive",
		"whatsapp_account": row.whatsapp_account, "to": row.wa_number,
		"reference_doctype": "OneChat Contact", "reference_name": contact,
		"message": data["message"], "buttons": frappe.as_json({"type": "voice_call", "button": "Call now", "ttl_minutes": 15})})
	validate_message(doc)
	doc.insert()
	conversations.stop_for_agent(contact)
	return {"reference": doc.name, "status": doc.status}
