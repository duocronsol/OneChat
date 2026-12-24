"""Customer-initiated WhatsApp call invitation, sent through the existing message ledger.

The voice_call format follows Whatomate's interactive-button contract at
f341507f and WhatsApp calling CTA documentation. This is not outbound calling.
"""

import re

import frappe
from frappe import _

from onechat.inbox import accounts, contact_accounts, conversations, visibility
from onechat.workspace.session import require


def enabled_for(account):
	from onechat.calling.ledger import account_enabled
	from onechat.calling.settings import feature

	return bool(account_enabled(account) and feature(account, "voice_cta"))


def payload(body, spec):
	if not isinstance(body, str) or not body.strip() or len(body) > 1024 or not isinstance(spec, dict):
		raise ValueError("Invalid call invitation text.")
	button = spec.get("button") or "Call now"
	ttl = spec.get("ttl_minutes", 15)
	if (
		not isinstance(button, str)
		or not button.strip()
		or len(button) > 20
		or type(ttl) is not int
		or not 1 <= ttl <= 1440
	):
		raise ValueError("Invalid call invitation button.")
	params = {"display_text": button, "ttl_minutes": ttl}
	if "payload" in spec:
		from onechat.calling.invitation_tracking import valid_payload

		if not valid_payload(spec["payload"]):
			raise ValueError("Invalid call invitation correlation.")
		params["payload"] = spec["payload"]
	return {
		"type": "voice_call",
		"body": {"text": body},
		"action": {"name": "voice_call", "parameters": params},
	}


def validate_message(doc):
	# Exact issue writer path. This is intentionally narrower than legacy
	# invitations: only the current owner and a prepared correlated record.
	if doc.get("issue_conversation"):
		if doc.flags.onechat_flow and doc.get("source") == "Bot":
			from onechat.calling.flow_invitation import validate_scoped_message

			return validate_scoped_message(doc)
		import json

		from onechat.calling import direct_invitation
		from onechat.calling import invitation_tracking as tracking
		from onechat.calling.issue_destination import contact_number
		from onechat.inbox import issue_store as store

		require("OneChat Message", "create")
		if not doc.flags.onechat_issue_writer or not direct_invitation.send_scope(doc):
			store.deny()
		row = store.read(doc.issue_conversation, frappe.session.user)
		if not enabled_for(row.whatsapp_account) or not tracking.enabled_for(row.whatsapp_account):
			store.deny()
		spec = json.loads(doc.buttons or "{}")
		token = spec.get("payload")
		if not tracking.valid_payload(token) or not frappe.db.exists(
			tracking.DOCTYPE,
			{
				"payload_digest": tracking.digest(token),
				"account": row.whatsapp_account,
				"contact": row.contact,
				"issue_conversation": row.name,
				"requested_by": frappe.session.user,
				"target_agent": frappe.session.user,
				"status": "Preparing",
			},
		):
			store.deny()
		number = contact_number(row.whatsapp_account, row.contact)
		if (
			not number
			or number != doc.to
			or not direct_invitation.open_window(row.contact, row.whatsapp_account)
		):
			store.deny()
		return
	from onechat.workspace import numbers

	contact = doc.reference_name if doc.reference_doctype == "OneChat Contact" else None
	if not contact or not enabled_for(doc.whatsapp_account):
		frappe.throw(_("Calling invitations are not enabled for this conversation."))
	conversations.guard()
	require("OneChat Message", "create")
	visibility.check(contact)
	row = frappe.get_doc("OneChat Contact", contact)
	if (
		row.disable
		or row.channel != "WhatsApp"
		or row.whatsapp_account != doc.whatsapp_account
		or not re.fullmatch(r"[0-9]{7,15}", row.wa_number or "")
		or row.wa_number != conversations.digits(doc.to)
	):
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
	# The legacy conversation action must use the same durable correlation
	# contract as the call dialog. Never silently send an ordinary IVR CTA.
	from onechat.calling.direct_invitation import send as tracked_send

	result = tracked_send(contact, data["message"], ttl_minutes=15, agent=frappe.session.user, confirm="SEND")
	if result.get("status") == "sent":
		conversations.stop_for_agent(contact)
	return result
