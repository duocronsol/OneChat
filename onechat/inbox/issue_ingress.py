"""Route authenticated inbound messages before legacy contact-wide handlers.

The provider webhook must resolve the exact account and contact and persist
the message before this hook runs. Selector delivery is queued after commit.
"""

import json

import frappe

from onechat.inbox import issue_selector as selector
from onechat.inbox import issue_store as store
from onechat.inbox import issue_events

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
		return {"action": result["action"], "issue": result["issue"], "reason": "navigation_choice" if result.get("navigation") else "customer_choice", "pending_message": result["pending_message"]}
	if row.content_type == "reaction":
		return reaction(row)
	# A stale interactive reply to a closed issue is not a new request.
	# Valid selectors were consumed above and CSAT is consumed before routing.
	if row.content_type == "button":
		quoted = frappe.db.get_value(store.MESSAGE, {"message_id": row.reply_to_message_id,
			"whatsapp_contact": contact, "whatsapp_account": account, "issue_route_state": "Linked"},
			"issue_conversation") if row.reply_to_message_id else None
		closed = quoted and frappe.db.get_value(store.ISSUE, {"name": quoted,
			"contact": contact, "whatsapp_account": account, "issue_access_state": "Verified"}, "status") == "Resolved"
		active = frappe.db.exists(store.ISSUE, {"contact": contact, "whatsapp_account": account,
			"issue_access_state": "Verified", "status": ["in", ["Open", "Pending"]]}) if not quoted else True
		if closed or not active:
			frappe.db.set_value(store.MESSAGE, row.name, "issue_route_state", "Control", update_modified=False)
			return {"action": "control", "reason": "stale_button"}
	# Explicit navigation always offers the selector, including during a bot flow.
	if row.content_type == "text" and not row.is_reply and (row.message or "").strip().casefold() == "choose conversation":
		frappe.db.set_value(store.MESSAGE, row.name, "issue_route_state", "Review", update_modified=False)
		choices = selector.offer(contact, account, row.name)
		return {"action": "menu", "pending_message": row.name, "menu": menu(choices)}
	# Exact customer command only; not an AI guess and not a substring.
	new = bool(
		row.content_type == "text"
		and not row.is_reply
		and (row.message or "").strip().casefold() == "start new conversation"
	)
	greeting = bool(row.content_type == "text" and not row.is_reply and (row.message or "").strip().casefold().rstrip("!.") in {"hi", "hello", "hey", "good morning", "good afternoon", "good evening"})
	result = store.route_message(row.name, new=new, fresh_greeting=True) if greeting else store.route_message(row.name, new=new)
	if result["action"] == "select":
		choices = selector.offer(contact, account, row.name)
		return {"action": "menu", "pending_message": row.name, "menu": menu(choices)}
	return result


def on_message(doc, method=None):
	"""Route authenticated inbound WhatsApp messages before legacy handlers."""
	if doc.get("type") != "Incoming":
		if (
			doc.get("type") == "Outgoing"
			and doc.get("issue_conversation")
			and doc.get("issue_route_state") == "Linked"
			and doc.flags.get("onechat_issue_writer")
		):
			issue = doc.issue_conversation
			row = frappe.db.get_value(store.ISSUE, issue, ["bot_replies", "contact", "whatsapp_account", "issue_access_state"], as_dict=True, for_update=True)
			if (row and row.issue_access_state == "Verified"
				and (row.contact, row.whatsapp_account) == (doc.get("whatsapp_contact"), doc.get("whatsapp_account"))):
				if doc.flags.get("onechat_flow"):
					frappe.db.set_value(store.ISSUE, issue, {"bot_replies": int(row.bot_replies or 0) + 1, "issue_last_message_at": doc.creation}, update_modified=False)
				issue_events.publish(issue)
		return
	account = doc.get("whatsapp_account")
	if not account or frappe.db.get_value("OneChat Account", account, "channel") != "WhatsApp":
		return
	from onechat.inbox import accounts, conversations, issue_security

	if not issue_security.ready():
		return
	contact = (
		doc.get("whatsapp_contact")
		or (doc.reference_name if doc.reference_doctype == store.CONTACT else None)
		or conversations.ensure_contact(doc)
	)
	if not contact or not frappe.db.exists(store.CONTACT, contact):
		return
	# Resolve and persist the contact/account pair before issue routing. The
	# legacy contact hook normally does this later in the chain; issue routing
	# runs first so it must establish the same exact provider scope itself.
	refs = {"whatsapp_contact": contact}
	if not doc.reference_doctype:
		refs.update({"reference_doctype": store.CONTACT, "reference_name": contact})
	if doc.get("whatsapp_contact") != contact or not doc.reference_doctype:
		frappe.db.set_value(store.MESSAGE, doc.name, refs, update_modified=False)
	doc.update(refs)
	contact_row = frappe.db.get_value(store.CONTACT, contact, ["whatsapp_account", "team"], as_dict=True)
	contact_updates = {}
	if doc.type == "Incoming" and contact_row.whatsapp_account != account:
		contact_updates["whatsapp_account"] = account
	if doc.type == "Incoming" and not contact_row.team:
		team = accounts.team_for(account)
		if team:
			contact_updates["team"] = team
	if contact_updates:
		frappe.db.set_value(store.CONTACT, contact, contact_updates, update_modified=False)
	managed = issue_security.managed(contact)
	settings_exists = frappe.db.exists("DocType", "OneChat Settings")
	settings_has_flag = (
		frappe.get_meta("OneChat Settings").has_field("issue_inbox_enabled") if settings_exists else False
	)
	enabled = bool(
		frappe.db.get_single_value("OneChat Settings", "issue_inbox_enabled") if settings_has_flag else 0
	)
	if not managed and not enabled:
		return
	if not account:
		store.deny()
	from onechat.inbox import contact_accounts

	# Record the exact account association before issue_store takes its contact
	# lock. A contact can legitimately have more than one WhatsApp account.
	contact_accounts.touch(contact, doc, (doc.get("message") or "")[:240], unread=False)
	from onechat.inbox import issue_survey
	if issue_survey.consume(doc, contact, account):
		doc.flags.onechat_managed_contact_checked = True
		doc.flags.onechat_managed_contact = True
		return
	# Consent keywords are processed by the existing consent handler later in
	# this hook chain. They must not create a customer issue or enter a bot flow.
	from onechat.inbox.consent import START_WORDS, STOP_WORDS, keyword
	word = keyword(doc.get("message") or "") if doc.get("content_type") == "text" else ""
	if word in START_WORDS | STOP_WORDS:
		frappe.db.set_value(store.MESSAGE, doc.name, "issue_route_state", "Control", update_modified=False)
		result = {"action": "control", "reason": "consent_keyword"}
	else:
		frappe.db.savepoint("onechat_issue_route")
		try:
			result = route(doc.name, contact, account)
		except Exception:
			frappe.db.rollback(save_point="onechat_issue_route")
			# A failed route must never fall through to contact-wide handlers.
			# Keep the message in the private review queue for an agent to inspect.
			frappe.db.set_value(store.MESSAGE, doc.name, "issue_route_state", "Review", update_modified=False)
			frappe.log_error(title="OneChat issue routing")
			result = {"action": "hold", "reason": "routing_error"}
	issue = result.get("issue")
	# All managed messages, including selection controls and review messages,
	# must bypass legacy contact-wide hooks.
	doc.flags.onechat_managed_contact_checked = True
	doc.flags.onechat_managed_contact = True
	if result.get("reason") == "customer_choice":
		# The selector callback is control data. Run automation for the actual
		# pending message now that it has been explicitly placed in an issue.
		doc.issue_route_state = "Control"
		from onechat.automation import engine

		pending = frappe.get_doc(store.MESSAGE, result["pending_message"])
		engine.on_message(pending)
	elif result.get("reason") == "navigation_choice":
		doc.issue_route_state = "Control"
	elif issue:
		doc.issue_conversation = issue
		doc.issue_route_state = "Linked"
	elif result.get("action") == "control":
		doc.issue_route_state = "Control"
	else:
		doc.issue_route_state = "Review"

	if result.get("action") == "menu":
		frappe.enqueue(
			"onechat.inbox.issue_delivery.send_selector",
			contact=contact,
			account=account,
			pending_message=result["pending_message"],
			menu=result["menu"],
			queue="short",
			enqueue_after_commit=True,
			timeout=60,
		)
	issue = result.get("issue")
	if issue:
		issue_events.publish(issue)


def on_status(doc, method=None):
	"""Delivery-state changes must refresh only the authorized issue owner."""
	if doc.get("issue_route_state") != "Linked" or not doc.get("issue_conversation"):
		return
	row = frappe.db.get_value(store.ISSUE, doc.issue_conversation, store.FIELDS, as_dict=True)
	if row and (row.contact, row.whatsapp_account) == (doc.get("whatsapp_contact"), doc.get("whatsapp_account")):
		if doc.get("type") == "Outgoing":
			frappe.enqueue("onechat.inbox.issue_runtime.response_job", message_name=doc.name,
				queue="short", enqueue_after_commit=True, timeout=30,
				job_id="onechat-issue-response-" + doc.name, deduplicate=True)
	if row and (row.contact, row.whatsapp_account) == (doc.get("whatsapp_contact"), doc.get("whatsapp_account")):
		issue_events.publish(row.name)
