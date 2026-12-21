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
			"content_type",
			"message",
		],
		as_dict=True,
		for_update=True,
	)


def anchor_valid(row, contact, account, navigation=False):
	if not row or row.type != "Incoming" or (row.whatsapp_contact, row.whatsapp_account) != (contact, account):
		return False
	if not navigation:
		return row.issue_route_state == "Review" and not row.issue_conversation and not getattr(row, "is_reply", False)
	# A flow may offer navigation using an already linked incoming message
	# as its anchor. This message will never be moved or replayed.
	return bool(row.issue_route_state == "Linked" and row.issue_conversation and frappe.db.exists(store.ISSUE, {
		"name": row.issue_conversation, "contact": contact, "whatsapp_account": account,
		"issue_access_state": "Verified", "status": ["in", ["Open", "Pending"]],
	}))


def cancel_for_issue(issue, contact, account):
	# Cancel only choices attached to the closed issue; alternatives for
	# independent active issues and unrelated customer sessions stay intact.
	frappe.db.sql(
		"""update `tabOneChat Issue Choice` c
		left join `tabOneChat Message` m on m.name=c.pending_message
		set c.state='Cancelled'
		where c.contact=%s and c.account=%s and c.state='Pending'
		and (c.target_issue=%s or (m.issue_conversation=%s and m.issue_route_state='Linked'
		and m.whatsapp_contact=%s and m.whatsapp_account=%s))""",
		(contact, account, issue, issue, contact, account),
	)


def offer(contact, account, message, *, offset=0, navigation=False):
	store.lock_contact(contact, account)
	row = pending(message)
	if not anchor_valid(row, contact, account, navigation):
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
		return offer(contact, account, message, offset=0, navigation=navigation)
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
			navigation=int(bool(navigation)),
			target_issue=target,
			action=action,
			page_offset=page,
			state="Pending",
			expires_at=expires,
		).insert(ignore_permissions=True)
		choices.append({"id": token, "title": title[:24], "description": description[:72]})

	from onechat.calling.voice_issue import reference
	for target in rows[:PAGE_SIZE]:
		add(
			"Continue",
			"Continue existing" if len(rows) == 1 and not offset else (target.subject or "Conversation")[:15] + " · " + target.name[-5:],
			"Ref " + reference(target.name) + " · " + (target.subject or ""),
			target.name,
		)
	if offset:
		add("Previous", "Previous conversations", page=offset - PAGE_SIZE)
	if len(rows) > PAGE_SIZE and offset + PAGE_SIZE <= MAX_OFFSET:
		add("Next", "More conversations", page=offset + PAGE_SIZE)
	add("New", "New Issue", "Create a separate conversation")
	return {"state": "ready", "choices": choices, "page": offset // PAGE_SIZE + 1}


def clear_selection(contact, account):
	stamp = now_datetime()
	frappe.db.sql(
		"update `tabOneChat Issue Choice` set expires_at=%s "
		"where contact=%s and account=%s and state='Consumed' and expires_at>%s",
		(stamp, contact, account, stamp),
	)


def selected_issue(contact, account):
	"""A recent, explicit customer choice is scoped to this contact/account.
	A newer outstanding menu suspends the choice; quotes always take priority.
	"""
	row = frappe.db.get_value(DOCTYPE, {
		"contact": contact, "account": account, "state": "Consumed",
		"action": ["in", ["Continue", "New"]], "expires_at": [">", now_datetime()],
	}, ["target_issue", "modified"], as_dict=True, order_by="modified desc,name desc")
	if not row or not row.target_issue or frappe.db.exists(DOCTYPE, {
		"contact": contact, "account": account, "state": "Pending",
		"creation": [">=", row.modified], "expires_at": [">", now_datetime()],
	}):
		return None
	return frappe.db.get_value(store.ISSUE, {
		"name": row.target_issue, "contact": contact, "whatsapp_account": account,
		"issue_access_state": "Verified", "status": ["in", ["Open", "Pending"]],
	}, "name")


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
			"navigation",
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
	linked_navigation = bool(getattr(row, "navigation", False))
	if not anchor_valid(msg, contact, account, linked_navigation):
		store.deny()
	if row.action in ("Next", "Previous") and not row.target_issue:
		result = offer(contact, account, msg.name, offset=int(row.page_offset or 0), navigation=linked_navigation)
		frappe.db.set_value(DOCTYPE, key, "state", "Consumed", update_modified=False)
		return {"action": "page", "pending_message": msg.name, **result}
	# An explicit navigation command is control data, not a message in the
	# selected agent's conversation. Never replay it to the target bot.
	navigation = linked_navigation or (msg.content_type == "text" and not msg.is_reply and (msg.message or "").strip().casefold() == "choose conversation")
	if navigation:
		if row.action == "Continue" and row.target_issue:
			target = frappe.db.get_value(store.ISSUE, {
				"name": row.target_issue, "contact": contact, "whatsapp_account": account,
				"issue_access_state": "Verified", "status": ["in", ["Open", "Pending"]],
			}, "name")
			if not target:
				store.deny()
			result = {"action": "route", "issue": target}
		elif row.action == "New" and not row.target_issue:
			from onechat.inbox.issue_assignment import pick

			owner, team = pick(contact, account)
			target = store.create(contact, account, "New conversation", assigned_to=owner, team=team, assignment_source="automatic").name
			result = {"action": "create", "issue": target}
		else:
			store.deny()
		if not linked_navigation:
			frappe.db.set_value(store.MESSAGE, msg.name, "issue_route_state", "Control", update_modified=False)
	elif row.action == "Continue" and row.target_issue:
		if not frappe.db.exists(store.ISSUE, {"name": row.target_issue, "contact": contact,
			"whatsapp_account": account, "issue_access_state": "Verified", "status": ["in", ["Open", "Pending"]]}):
			store.deny()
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
	frappe.db.set_value(DOCTYPE, key, {"state": "Consumed", "target_issue": result["issue"]})
	if row.action == "New" and result["action"] == "create":
		frappe.enqueue(
			"onechat.inbox.issue_delivery.send_reference",
			issue=result["issue"], choice=key, contact=contact, account=account,
			queue="short", enqueue_after_commit=True, timeout=60,
			job_id="onechat-new-reference-" + key, deduplicate=True,
		)
	return {**result, "pending_message": msg.name, "navigation": navigation}
