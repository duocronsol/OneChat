"""Private customer choice correlation for ambiguous WhatsApp messages.

Only the authenticated provider adapter may call consume, after resolving
the exact customer/account. Never interpret arbitrary text as a token.
Tokens are opaque, short lived, one use, and stored only as digests.
"""

import hashlib
import re
import secrets

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime

from onechat.inbox import issue_store as store

DOCTYPE = "OneChat Issue Choice"
TOKEN = re.compile(r"oci_[0-9a-f]{48}\Z")
PAGE_SIZE = 7
MAX_OFFSET = 700


def digest(value):
	return hashlib.sha256(value.encode()).hexdigest()


def pending(message):
	return frappe.db.get_value(
		store.MESSAGE,
		message,
		[
			"name",
			"whatsapp_contact",
			"whatsapp_account",
			"type",
			"issue_route_state",
			"issue_conversation",
			"is_reply",
		],
		as_dict=True,
		for_update=True,
	)


def offer(contact, account, message, *, offset=0):
	store.lock_contact(contact, account)
	row = pending(message)
	if (
		not row
		or row.type != "Incoming"
		or row.issue_route_state != "Review"
		or row.issue_conversation
		or row.is_reply
		or (row.whatsapp_contact, row.whatsapp_account) != (contact, account)
	):
		store.deny()
	if type(offset) is not int or offset < 0 or offset > MAX_OFFSET or offset % PAGE_SIZE:
		store.deny()
	# Serialize replacement with consumption under the same contact lock.
	frappe.db.sql(
		"update `tabOneChat Issue Choice` set state='Cancelled' where pending_message=%s and state='Pending'",
		(message,),
	)
	rows = frappe.get_all(
		store.ISSUE,
		filters={
			"contact": contact,
			"whatsapp_account": account,
			"issue_access_state": "Verified",
			"status": ["in", ["Open", "Pending"]],
		},
		fields=["name", "subject"],
		order_by="opened_at desc,name desc",
		limit_start=offset,
		limit_page_length=PAGE_SIZE + 1,
	)
	if not rows and offset:
		# A closed issue may have shortened the active roster. Rebuild from
		# the first page rather than leave the customer stranded.
		return offer(contact, account, message, offset=0)
	batch = secrets.token_hex(24)
	expires = add_to_date(now_datetime(), minutes=15)
	choices = []

	def add(action, title, description="", target=None, page=0):
		token = "oci_" + secrets.token_hex(24)
		frappe.get_doc(
			doctype=DOCTYPE,
			record_key=digest(token),
			batch_key=batch,
			contact=contact,
			account=account,
			pending_message=message,
			target_issue=target,
			action=action,
			page_offset=page,
			state="Pending",
			expires_at=expires,
		).insert(ignore_permissions=True)
		choices.append({"id": token, "title": title[:24], "description": description[:72]})

	for target in rows[:PAGE_SIZE]:
		add(
			"Continue",
			"Continue existing" if len(rows) == 1 and not offset else (target.subject or "Conversation")[:15] + " · " + target.name[-5:],
			target.subject or "",
			target.name,
		)
	if offset:
		add("Previous", "Previous conversations", page=offset - PAGE_SIZE)
	if len(rows) > PAGE_SIZE and offset + PAGE_SIZE <= MAX_OFFSET:
		add("Next", "More conversations", page=offset + PAGE_SIZE)
	add("New", "Start new conversation", "Create a separate issue")
	return {"state": "ready", "choices": choices, "page": offset // PAGE_SIZE + 1}


def consume(contact, account, token):
	if not isinstance(token, str) or not TOKEN.fullmatch(token):
		store.deny()
	store.lock_contact(contact, account)
	key = digest(token)
	row = frappe.db.get_value(
		DOCTYPE,
		key,
		[
			"name",
			"batch_key",
			"contact",
			"account",
			"pending_message",
			"target_issue",
			"action",
			"page_offset",
			"expires_at",
			"state",
		],
		as_dict=True,
		for_update=True,
	)
	if (
		not row
		or row.state != "Pending"
		or (row.contact, row.account) != (contact, account)
		or get_datetime(row.expires_at) <= now_datetime()
	):
		store.deny()
	msg = pending(row.pending_message)
	if (
		not msg
		or msg.type != "Incoming"
		or msg.issue_conversation
		or msg.issue_route_state != "Review"
		or (msg.whatsapp_contact, msg.whatsapp_account) != (contact, account)
	):
		store.deny()
	if row.action in ("Next", "Previous") and not row.target_issue:
		result = offer(contact, account, msg.name, offset=int(row.page_offset or 0))
		frappe.db.set_value(DOCTYPE, key, "state", "Consumed", update_modified=False)
		return {"action": "page", "pending_message": msg.name, **result}
	if row.action == "Continue" and row.target_issue:
		result = store.route_message(msg.name, explicit=row.target_issue)
	elif row.action == "New" and not row.target_issue:
		result = store.route_message(msg.name, new=True)
	else:
		store.deny()
	if result["action"] not in ("create", "route"):
		store.deny()
	frappe.db.sql(
		"update `tabOneChat Issue Choice` set state='Cancelled' where batch_key=%s and state='Pending'",
		(row.batch_key,),
	)
	frappe.db.set_value(DOCTYPE, key, "state", "Consumed", update_modified=False)
	return {**result, "pending_message": msg.name}
