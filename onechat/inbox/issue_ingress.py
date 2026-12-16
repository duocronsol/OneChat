"""Private adapter for authenticated inbound messages, with no network effects.

Call only from a verified provider ingress after exact account/contact
resolution and persistence, before any legacy routing or notifications.
The returned menu is an intent for the future after-commit delivery
adapter. This module does not activate itself or send provider requests.
"""

import json

import frappe

from onechat.inbox import issue_selector as selector
from onechat.inbox import issue_store as store

FIELDS = [
	"name",
	"type",
	"content_type",
	"message",
	"buttons",
	"whatsapp_contact",
	"whatsapp_account",
	"issue_conversation",
	"issue_route_state",
	"is_reply",
	"reply_to_message_id",
]


def choice_id(row):
	if row.content_type != "button":
		return None
	try:
		payload = json.loads(row.buttons or "{}")
	except (TypeError, ValueError):
		return None
	value = payload.get("reply_id") if isinstance(payload, dict) else None
	return value if isinstance(value, str) and value.startswith("oci_") else None


def menu(result):
	return {
		"type": "list",
		"button": "Choose conversation",
		"section": "Your conversations",
		"options": result["choices"],
	}


def reaction(row):
	found = (
		frappe.get_all(
			store.MESSAGE,
			filters={
				"whatsapp_contact": row.whatsapp_contact,
				"whatsapp_account": row.whatsapp_account,
				"message_id": row.reply_to_message_id,
				"issue_route_state": "Linked",
			},
			fields=["issue_conversation"],
			limit_page_length=2,
		)
		if row.reply_to_message_id
		else []
	)
	key = found[0].issue_conversation if len(found) == 1 else None
	issue = (
		frappe.db.get_value(
			store.ISSUE,
			key,
			["contact", "whatsapp_account", "issue_access_state"],
			as_dict=True,
			for_update=True,
		)
		if key
		else None
	)
	if (
		not issue
		or issue.issue_access_state != "Verified"
		or (issue.contact, issue.whatsapp_account) != (row.whatsapp_contact, row.whatsapp_account)
	):
		frappe.db.set_value(store.MESSAGE, row.name, "issue_route_state", "Review", update_modified=False)
		return {"action": "hold", "reason": "unverified_reaction"}
	frappe.db.set_value(
		store.MESSAGE,
		row.name,
		{"issue_conversation": key, "issue_route_state": "Linked"},
		update_modified=False,
	)
	# Reactions never create an issue, reopen it or increment unread.
	return {"action": "reaction", "issue": key}


def route(message_name, contact, account):
	store.lock_contact(contact, account)
	row = frappe.db.get_value(store.MESSAGE, message_name, FIELDS, as_dict=True, for_update=True)
	if (
		not row
		or row.type != "Incoming"
		or (row.whatsapp_contact, row.whatsapp_account) != (contact, account)
	):
		store.deny()
	if row.issue_route_state == "Control":
		return {"action": "control", "reason": "already_handled"}
	if row.issue_route_state == "Linked":
		return {"action": "route", "issue": row.issue_conversation, "reason": "already_linked"}
	token = choice_id(row)
	if token is not None:
		# Control callbacks are not customer content. Never run the legacy
		# global chatbot or expose opaque selection tokens in an issue thread.
		if not selector.TOKEN.fullmatch(token):
			frappe.db.set_value(
				store.MESSAGE, row.name, "issue_route_state", "Control", update_modified=False
			)
			return {"action": "control", "reason": "invalid_choice"}
		frappe.db.savepoint("onechat_issue_choice")
		try:
			result = selector.consume(contact, account, token)
		except frappe.PermissionError:
			frappe.db.rollback(save_point="onechat_issue_choice")
			frappe.db.set_value(
				store.MESSAGE, row.name, "issue_route_state", "Control", update_modified=False
			)
			return {"action": "control", "reason": "invalid_or_expired_choice"}
		frappe.db.set_value(store.MESSAGE, row.name, "issue_route_state", "Control", update_modified=False)
		if result["action"] == "page":
			return {"action": "menu", "pending_message": result["pending_message"], "menu": menu(result)}
		return {"action": result["action"], "issue": result["issue"], "reason": "customer_choice"}
	if row.content_type == "reaction":
		return reaction(row)
	# Exact customer command only; not an AI guess and not a substring.
	new = bool(
		row.content_type == "text"
		and not row.is_reply
		and (row.message or "").strip().casefold() == "start new conversation"
	)
	result = store.route_message(row.name, new=new)
	if result["action"] == "select":
		choices = selector.offer(contact, account, row.name)
		return {"action": "menu", "pending_message": row.name, "menu": menu(choices)}
	return result
