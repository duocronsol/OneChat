"""Staged conversation-scoped persistence. No public RPCs or webhook cutover.

Only use inside a trusted transaction after message/contact/account identity
has been established. Existing contact-centric hooks are deliberately not
changed in this foundation branch; they must be retired before activation.
"""

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime, time_diff_in_seconds

from onechat.inbox import accounts, visibility
from onechat.inbox.issue_policy import Issue, alertable, decide, readable
from onechat.workspace import numbers, session

ISSUE = "OneChat Conversation"
CONTACT = "OneChat Contact"
MESSAGE = "OneChat Message"
FIELDS = [
	"name",
	"contact",
	"whatsapp_account",
	"channel",
	"subject",
	"status",
	"assigned_to",
	"team",
	"issue_access_state",
	"issue_priority",
	"issue_unread_count",
	"issue_last_message_at",
	"issue_sla_due_at",
	"issue_snoozed_until",
	"issue_archived",
	"issue_archived_at",
	"issue_restored_at",
	"issue_archived_by",
	"issue_retention_hold",
	"issue_purged_at",
	"opened_at",
	"resolved_at",
	"resolved_by",
	"resolution_reason",
	"resolution_note",
	"csat_score",
	"csat_asked_at",
	"csat_at",
	"previous_conversation",
	"related_conversation",
]


def deny():
	frappe.throw(_("Conversation is unavailable."), frappe.PermissionError)


def enabled_agent(user):
	return bool(
		user
		and session.can_use_app(user)
		and (session.is_admin(user) or frappe.db.exists("OneChat User", {"user": user, "enabled": 1}))
	)


def account_allowed(account, user):
	return bool(account and accounts.can_use(account, user) and account not in numbers.hidden(user))


def allowed(row, user, *, alert=False):
	if not row:
		return False
	args = dict(
		registered=enabled_agent(user),
		account_allowed=account_allowed(row.whatsapp_account, user),
		assigned=row.assigned_to,
		user=user,
		review=row.issue_access_state != "Verified",
	)
	return (
		(not row.get("issue_archived") and not row.get("issue_purged_at") and alertable(**args))
		if alert
		else readable(**args, supervisor=session.is_admin(user))
	)


def read(name, user, lock=False):
	if not isinstance(name, str) or not 0 < len(name) <= 140:
		deny()
	row = frappe.db.get_value(ISSUE, name, FIELDS, as_dict=True, for_update=lock)
	if not allowed(row, user) or row.get("issue_purged_at"):
		deny()
	return row


def scoped_filters(user, view="all", label=None):
	if not enabled_agent(user):
		deny()
	filters = {
		"issue_access_state": "Verified",
		"whatsapp_account": ["is", "set"],
		"issue_archived": 0,
		"issue_purged_at": ["is", "not set"],
	}
	if not session.is_admin(user):
		filters["assigned_to"] = user
	hidden = set(numbers.hidden(user)) | accounts.blocked(user)
	if hidden:
		filters["whatsapp_account"] = ["not in", sorted(hidden | {""})]
	if view == "mine":
		filters["assigned_to"] = user
	elif view == "unread":
		filters["issue_unread_count"] = [">", 0]
	elif view == "overdue":
		filters.update(status=["in", ["Open", "Pending"]], issue_sla_due_at=["<=", now_datetime()])
	elif view == "snoozed":
		filters.update(status=["in", ["Open", "Pending"]], issue_snoozed_until=[">", now_datetime()])
	elif view == "followups":
		ids = frappe.get_all(
			"OneChat Reminder",
			filters={"user": user, "status": "Pending", "issue_conversation": ["is", "set"]},
			pluck="issue_conversation",
			limit_page_length=0,
		)
		filters.update(assigned_to=user, name=["in", ids or [""]])
	if label:
		ids = frappe.get_all(
			"OneChat Contact Label",
			filters={"parenttype": ISSUE, "parentfield": "issue_labels", "label": label},
			pluck="parent",
			limit_page_length=0,
		)
		filters["name"] = [
			"in",
			sorted(set(ids) & set(filters["name"][1])) if "name" in filters else ids or [""],
		]
	return filters


def counts(user):
	base = scoped_filters(user)
	return {
		key: frappe.db.count(ISSUE, filters)
		for key, filters in {
			"unread": scoped_filters(user, "unread"),
			"mine": scoped_filters(user, "mine"),
			"mine_unread": {**scoped_filters(user, "mine"), "issue_unread_count": [">", 0]},
			"open": {**base, "status": "Open"},
			"pending": {**base, "status": "Pending"},
			"overdue": scoped_filters(user, "overdue"),
			"snoozed": scoped_filters(user, "snoozed"),
			"followups": scoped_filters(user, "followups"),
		}.items()
	}


def list_issues(user, limit=30, start=0, status=None, verified_only=False, view="all", search="", label=None):
	if not enabled_agent(user):
		deny()
	limit = min(100, max(1, int(limit)))
	start = max(0, int(start))
	if status == "Archived":
		from onechat.inbox.issue_retention import archive_list

		return archive_list(user, start, limit, search, view, label)
	filters = scoped_filters(user, view, label)
	if status in ("Open", "Pending", "Resolved"):
		if view in ("overdue", "snoozed") and status == "Resolved":
			return []
		filters["status"] = status
	or_filters = None
	if search:
		term = "%" + search[:100] + "%"
		found = frappe.get_all(
			CONTACT,
			or_filters={"contact_name": ["like", term], "mobile_no": ["like", term]},
			pluck="name",
			limit_page_length=500,
		)
		or_filters = {"subject": ["like", term], "name": ["like", term], "contact": ["in", found or [""]]}
	rows = frappe.get_all(
		ISSUE,
		filters=filters,
		or_filters=or_filters,
		fields=FIELDS,
		order_by="issue_last_message_at desc,opened_at desc,name desc",
		limit_start=start,
		limit_page_length=limit,
	)
	# The list exposes only issue metadata, not another conversation's last
	# message, subject, participants, links or history.
	return [project(row, user) for row in rows if allowed(row, user)]


def project(row, user):
	value = dict(row)
	from frappe.utils import add_days

	from onechat.inbox.issue_retention import due, may_archive, policy

	value["can_archive"] = may_archive(row, user)
	value["can_retention_hold"] = (
		session.is_onechat_admin(user) and row.status == "Resolved" and not row.get("issue_purged_at")
	)
	value["can_purge"] = bool(
		value["can_retention_hold"]
		and row.get("issue_archived")
		and not row.get("issue_retention_hold")
		and due(row, "issue_archived_at", add_days(now_datetime(), -max(30, policy()["issue_purge_days"])))
	)
	if row.issue_access_state == "Verified":
		from onechat.calling.voice_issue import reference

		value["voice_reference"] = reference(row.name)
	# Identity-only projection; never import contact-wide previews/notes.
	identity = frappe.db.get_value(CONTACT, row.contact, ["contact_name", "mobile_no"], as_dict=True)
	value["contact_name"] = (identity or {}).get("contact_name") or row.contact
	value["mobile_no"] = (identity or {}).get("mobile_no")
	# Labels are independent; never fall back to another conversation's tags.
	value["labels"] = frappe.get_all(
		"OneChat Contact Label",
		filters={"parent": row.name, "parenttype": ISSUE, "parentfield": "issue_labels"},
		pluck="label",
		order_by="idx asc",
	)
	latest = frappe.db.get_value(
		MESSAGE,
		{
			"issue_conversation": row.name,
			"issue_route_state": "Linked",
			"whatsapp_contact": row.contact,
			"whatsapp_account": row.whatsapp_account,
		},
		["message", "content_type"],
		as_dict=True,
		order_by="creation desc,name desc",
	)
	from frappe.utils import strip_html

	value["preview"] = (strip_html(latest.message or "")[:140] or latest.content_type) if latest else ""
	for field in ("previous_conversation", "related_conversation"):
		target = value.get(field)
		if target:
			prior = frappe.db.get_value(ISSUE, target, FIELDS, as_dict=True)
			if (
				not prior
				or (prior.contact, prior.whatsapp_account) != (row.contact, row.whatsapp_account)
				or not allowed(prior, user)
			):
				value[field] = None
	return value


def message_rows(name, user, limit=40, before=None, names=None):
	row = read(name, user)
	filters = {
		"issue_conversation": name,
		"whatsapp_contact": row.contact,
		"whatsapp_account": row.whatsapp_account,
		"issue_route_state": "Linked",
	}
	if names is not None:
		if not names:
			return []
		filters["name"] = ["in", names]
	if before:
		filters["creation"] = ["<", get_datetime(before)]
	rows = frappe.get_all(
		MESSAGE,
		filters=filters,
		fields=[
			"name",
			"type",
			"content_type",
			"message",
			"status",
			"creation",
			"source",
			"attach",
			"message_type",
			"message_id",
			"is_reply",
			"reply_to_message_id",
		],
		order_by="creation desc,name desc",
		limit_page_length=min(100, max(1, int(limit))),
	)
	ids = [item.message_id for item in rows if item.message_id]
	reply_ids = [item.reply_to_message_id for item in rows if item.is_reply and item.reply_to_message_id]
	scope = {k: v for k, v in filters.items() if k not in ("creation", "name")}
	reactions = {}
	if ids:
		for reaction in frappe.get_all(
			MESSAGE,
			filters={**scope, "content_type": "reaction", "reply_to_message_id": ["in", ids]},
			fields=["reply_to_message_id", "type", "message"],
			order_by="creation asc,name asc",
			limit_page_length=0,
		):
			reactions.setdefault(reaction.reply_to_message_id, {})[reaction.type] = reaction.message
	replies = {}
	if reply_ids:
		for reply in frappe.get_all(
			MESSAGE,
			filters={**scope, "message_id": ["in", reply_ids]},
			fields=["name", "message_id", "type", "content_type", "message"],
			limit_page_length=100,
		):
			replies[reply.message_id] = {
				"name": reply.name,
				"type": reply.type,
				"content_type": reply.content_type,
				"text": reply.message,
			}
	for item in rows:
		item["reactions"] = [v for v in reactions.get(item.message_id, {}).values() if v]
		item["reply"] = replies.get(item.reply_to_message_id) if item.is_reply else None
		item.pop("message_id", None)
		item.pop("reply_to_message_id", None)
		url = item.pop("attach", None)
		if not isinstance(url, str) or not url.startswith("/private/files/"):
			continue
		file = frappe.db.get_value(
			"File",
			{
				"file_url": url,
				"is_private": 1,
				"attached_to_doctype": MESSAGE,
				"attached_to_name": item.name,
			},
			["file_name"],
			as_dict=True,
		)
		if not file:
			file = frappe.db.get_value(
				"File",
				{
					"file_url": url,
					"is_private": 1,
					"attached_to_doctype": ISSUE,
					"attached_to_name": row.name,
				},
				["file_name"],
				as_dict=True,
			)
		if file:
			item["attachment"] = {"url": url, "name": file.file_name}
	return rows


def lock_contact(contact, account):
	row = frappe.db.get_value(
		CONTACT, contact, ["name", "disable", "channel", "whatsapp_account"], as_dict=True, for_update=True
	)
	from onechat.inbox import contact_accounts

	linked_account = frappe.db.exists(
		contact_accounts.ROW,
		{"parent": contact, "parenttype": CONTACT, "account": account},
	)
	if not row or row.disable or not account or (not linked_account and row.whatsapp_account != account):
		deny()
	return row


def validate_owner(account, owner, team=None):
	if owner and not (enabled_agent(owner) and account_allowed(account, owner)):
		deny()
	if team:
		if not frappe.db.exists("OneChat Team", team):
			deny()
		eligible = accounts.teams_for(account)
		if eligible and team not in eligible:
			deny()
		if owner and not frappe.db.exists(
			"OneChat Team Member", {"parenttype": "OneChat Team", "parent": team, "user": owner}
		):
			deny()


def create(contact, account, subject, *, previous=None, assigned_to=None, team=None, assignment_source=None):
	row = lock_contact(contact, account)
	if not isinstance(subject, str) or not subject.strip() or len(subject.strip()) > 140:
		deny()
	if previous:
		old = frappe.db.get_value(
			ISSUE, previous, ["contact", "whatsapp_account"], as_dict=True, for_update=True
		)
		if not old or (old.contact, old.whatsapp_account) != (contact, account):
			deny()
	validate_owner(account, assigned_to, team)
	doc = frappe.get_doc(
		doctype=ISSUE,
		contact=contact,
		whatsapp_account=account,
		channel=row.channel,
		status="Open",
		subject=subject.strip(),
		opened_at=now_datetime(),
		previous_conversation=previous,
		assigned_to=assigned_to,
		team=team,
		issue_access_state="Verified",
	).insert(ignore_permissions=True)
	if assigned_to:
		from onechat.inbox.issue_activity import record

		record(
			doc,
			"assigned_to",
			None,
			assigned_to,
			automation=frappe.session.user == "Guest"
			or assignment_source in ("automatic", "flow_inherited", "ivr"),
			source=assignment_source,
		)
	return doc


def set_owner(name, actor, new_owner, team=None):
	# An agent may transfer only their own verified issue, never claim an
	# unassigned or another user's conversation. Supervisors can assign.
	row = read(name, actor)
	lock_contact(row.contact, row.whatsapp_account)
	row = read(name, actor, lock=True)
	if row.issue_access_state != "Verified" or row.status == "Resolved":
		deny()
	if not new_owner and not session.is_admin(actor):
		deny()
	validate_owner(row.whatsapp_account, new_owner, team)
	from onechat.inbox.issue_activity import change_locked

	change_locked(row, {"assigned_to": new_owner, "team": team}, actor=actor, source="manual")
	# Old owner and new owner receive identifier-free invalidation only.
	visibility.invalidate_access([row.assigned_to, new_owner])


def resolution_rules(row, actor):
	from onechat.inbox.conversations import resolve_config

	scope = {
		"issue_conversation": row.name,
		"whatsapp_contact": row.contact,
		"whatsapp_account": row.whatsapp_account,
		"issue_route_state": "Linked",
	}
	last = frappe.db.get_value(
		MESSAGE,
		{**scope, "content_type": ["not in", ["reaction", "flow"]]},
		"type",
		order_by="creation desc,name desc",
	)
	return {**resolve_config(), "is_admin": session.is_admin(actor), "waiting": last == "Incoming"}


def check_resolution(row, actor, reason, note, force):
	from frappe.utils import cint, strip_html

	rules = resolution_rules(row, actor)
	if rules["only_owner"] and not rules["is_admin"] and row.assigned_to != actor:
		deny()
	if rules["waiting"] and rules["when_waiting"] != "Allow":
		if rules["when_waiting"] == "Block" and not rules["is_admin"]:
			frappe.throw(
				_("The customer is waiting for a reply. Reply first, or ask an admin to resolve it.")
			)
		if not cint(force):
			frappe.throw(_("The customer is waiting for a reply. Confirm to resolve anyway."))
	if not isinstance(reason or "", str) or not isinstance(note or "", str):
		deny()
	reason = (reason or "").strip()
	note = strip_html(note or "").strip()
	if len(reason) > 140 or len(note) > 4096:
		frappe.throw(_("Resolution reason or note is too long."))
	if rules["require_reason"] and not reason:
		frappe.throw(_("Choose why this chat is resolved."))
	if reason and rules["reasons"] and reason not in rules["reasons"]:
		frappe.throw(_("Choose one of the resolution reasons."))
	if rules["require_note"] and not note:
		frappe.throw(_("Write a note about what was done before resolving this chat."))
	return reason, note


def resolve(name, actor, reason=None, note=None, force=0):
	return set_status(name, actor, "Resolved", reason=reason, note=note, force=force)


def close_locked(row, actor, reason, note, *, stop_sessions=True):
	"""Only called by a verified, locked agent or trusted flow transition."""
	from onechat.inbox import issue_events, issue_selector, issue_survey

	if stop_sessions:
		from onechat.automation import engine

		engine.stop_open_sessions(row.contact, _("Conversation resolved"), issue_conversation=row.name)
	stamp = now_datetime()
	frappe.db.set_value(
		ISSUE,
		row.name,
		{
			"status": "Resolved",
			"resolved_by": actor,
			"resolved_at": stamp,
			"resolution_reason": reason or None,
			"resolution_note": note or None,
			"issue_sla_due_at": None,
			"issue_sla_breached": 0,
			"issue_bot_session": None,
			"bot_flow": None,
			"issue_snoozed_until": None,
			"resolution_seconds": max(0, int(time_diff_in_seconds(stamp, row.opened_at)))
			if row.opened_at
			else 0,
		},
		update_modified=False,
	)
	issue_selector.cancel_for_issue(row.name, row.contact, row.whatsapp_account)
	issue_survey.queue(row.name)
	issue_events.publish(row.name)


def set_status(name, actor, status, reason=None, note=None, force=0):
	if status not in ("Open", "Pending", "Resolved"):
		deny()
	row = read(name, actor)
	lock_contact(row.contact, row.whatsapp_account)
	row = read(name, actor, lock=True)
	if row.issue_access_state != "Verified":
		deny()
	if row.status == status:
		return
	# Resolution is terminal: new work on a closed issue gets a new identity.
	if row.status == "Resolved":
		deny()
	if status == "Resolved":
		reason, note = check_resolution(row, actor, reason, note, force)
		close_locked(row, actor, reason, note)
	else:
		from onechat.inbox.issue_activity import change_locked

		change_locked(row, {"status": status}, actor=actor)
	visibility.invalidate_access([row.assigned_to, actor])


def route_message(message_name, *, explicit=None, new=False, fresh_greeting=False):
	"""Link an already persisted authenticated incoming message exactly once.
	Ambiguity remains private review state, not the contact's latest issue.
	Selector token verification is required before supplying explicit.
	"""
	msg = frappe.db.get_value(
		MESSAGE,
		message_name,
		[
			"name",
			"type",
			"whatsapp_contact",
			"whatsapp_account",
			"creation",
			"issue_conversation",
			"issue_route_state",
			"is_reply",
			"reply_to_message_id",
			"content_type",
		],
		as_dict=True,
	)
	if not msg or msg.type != "Incoming":
		deny()
	lock_contact(msg.whatsapp_contact, msg.whatsapp_account)
	current = frappe.db.get_value(MESSAGE, message_name, list(msg.keys()), as_dict=True, for_update=True)
	if not current or (current.whatsapp_contact, current.whatsapp_account) != (
		msg.whatsapp_contact,
		msg.whatsapp_account,
	):
		deny()
	if current.issue_route_state == "Control":
		return {"action": "hold", "reason": "control_message"}
	if current.issue_conversation:
		if current.issue_route_state != "Linked":
			return {"action": "hold", "reason": "historical_review"}
		return {"action": "route", "issue": current.issue_conversation, "reason": "already_linked"}
	rows = frappe.db.get_values(
		ISSUE,
		{
			"contact": msg.whatsapp_contact,
			"whatsapp_account": msg.whatsapp_account,
			"issue_access_state": "Verified",
		},
		[
			"name",
			"contact",
			"whatsapp_account",
			"opened_at",
			"resolved_at",
			"status",
			"issue_bot_session",
			"issue_last_message_at",
		],
		as_dict=True,
		for_update=True,
	)
	issues = [
		Issue(
			x.name,
			x.contact,
			x.whatsapp_account,
			get_datetime(x.opened_at),
			get_datetime(x.resolved_at) if x.resolved_at else None,
			x.status,
		)
		for x in rows
		if x.opened_at
	]
	reply = None
	if current.is_reply:
		# An unknown quote is not equivalent to no quote.
		reply = "unverified"
		if current.reply_to_message_id:
			found = frappe.get_all(
				MESSAGE,
				filters={
					"whatsapp_contact": msg.whatsapp_contact,
					"whatsapp_account": msg.whatsapp_account,
					"message_id": current.reply_to_message_id,
					"issue_route_state": "Linked",
				},
				pluck="issue_conversation",
				limit_page_length=2,
			)
			if len(found) == 1 and found[0]:
				reply = found[0]
	# A fresh greeting with an existing open issue offers the customer an
	# explicit new/continue choice, except while a verified bot awaits input.
	active = [x for x in rows if x.status in ("Open", "Pending")]
	last_closed = max(
		(get_datetime(x.resolved_at) for x in rows if x.status == "Resolved" and x.resolved_at), default=None
	)
	last_active = max(
		(
			get_datetime(x.issue_last_message_at or x.opened_at)
			for x in active
			if x.issue_last_message_at or x.opened_at
		),
		default=None,
	)
	# If a customer comes back after closing one issue while another remains
	# open, don't silently attach the fresh request to that unrelated issue.
	choose_existing = bool(
		len(active) == 1 and (fresh_greeting or (last_closed and last_active and last_closed > last_active))
	)
	if choose_existing and active[0].issue_bot_session:
		session = frappe.db.get_value(
			"OneChat Flow Session",
			active[0].issue_bot_session,
			["status", "issue_conversation", "contact", "whatsapp_account"],
			as_dict=True,
		)
		if (
			session
			and session.status in ("Waiting", "Running")
			and (session.issue_conversation, session.contact, session.whatsapp_account)
			== (active[0].name, msg.whatsapp_contact, msg.whatsapp_account)
		):
			choose_existing = False
	# An explicit new request or quote may change the customer\'s work item.
	# Retire prior menu preferences rather than route later free text back to them.
	if new or reply is not None:
		from onechat.inbox.issue_selector import clear_selection

		clear_selection(msg.whatsapp_contact, msg.whatsapp_account)
	# A recent authenticated customer choice establishes a limited context.
	# Explicit quotes, new requests and greetings take precedence.
	if explicit is None and reply is None and not new and not fresh_greeting:
		from onechat.inbox.issue_selector import selected_issue

		explicit = selected_issue(msg.whatsapp_contact, msg.whatsapp_account)
	decision = decide(
		msg.whatsapp_contact,
		msg.whatsapp_account,
		issues,
		reply=reply,
		explicit=explicit,
		new=new,
		choose_existing=choose_existing,
	)
	if decision.action in ("select", "hold"):
		frappe.db.set_value(MESSAGE, message_name, "issue_route_state", "Review", update_modified=False)
		return {"action": decision.action, "reason": decision.reason}
	key = decision.issue
	if decision.action == "create":
		from onechat.inbox.issue_assignment import pick

		owner, team = pick(msg.whatsapp_contact, msg.whatsapp_account)
		key = create(
			msg.whatsapp_contact,
			msg.whatsapp_account,
			"New conversation",
			previous=decision.previous,
			assigned_to=owner,
			team=team,
			assignment_source="automatic",
		).name
	row = frappe.db.get_value(
		ISSUE,
		key,
		["issue_unread_count", "issue_last_message_at", "incoming_count"],
		as_dict=True,
		for_update=True,
	)
	frappe.db.set_value(
		MESSAGE,
		message_name,
		{"issue_conversation": key, "issue_route_state": "Linked"},
		update_modified=False,
	)
	frappe.db.set_value(
		ISSUE,
		key,
		{
			"issue_unread_count": int(row.issue_unread_count or 0) + 1,
			"incoming_count": int(row.incoming_count or 0) + 1,
			"issue_last_message_at": max(get_datetime(row.issue_last_message_at), get_datetime(msg.creation))
			if row.issue_last_message_at
			else msg.creation,
		},
		update_modified=False,
	)
	from onechat.inbox import issue_runtime

	issue_runtime.incoming(key, msg.creation, msg.content_type)
	return {"action": decision.action, "issue": key, "reason": decision.reason}


def update_subject(name, actor, subject):
	row = read(name, actor)
	lock_contact(row.contact, row.whatsapp_account)
	row = read(name, actor, lock=True)
	if (
		row.issue_access_state != "Verified"
		or row.status == "Resolved"
		or not isinstance(subject, str)
		or not subject.strip()
		or len(subject.strip()) > 140
	):
		deny()
	from onechat.inbox.issue_activity import change_locked

	change_locked(row, {"subject": subject.strip()}, actor=actor)
	visibility.invalidate_access([row.assigned_to, actor])


def split(name, actor, subject, messages):
	"""Explicitly move selected messages to a new issue, never copy history.
	Quote and attachment integrity is checked before any history is moved.
	"""
	row = read(name, actor)
	lock_contact(row.contact, row.whatsapp_account)
	row = read(name, actor, lock=True)
	if row.issue_access_state != "Verified" or row.status == "Resolved":
		deny()
	return split_locked(row, subject, messages)


def split_locked(row, subject, messages, *, active_session=None):
	"""Trusted caller must hold the contact and exact verified issue locks."""
	name = row.name
	if (
		not isinstance(messages, list)
		or not 1 <= len(messages) <= 100
		or len(set(messages)) != len(messages)
		or not all(isinstance(k, str) and 0 < len(k) <= 140 for k in messages)
	):
		deny()
	found = frappe.db.get_values(
		MESSAGE,
		{
			"name": ["in", sorted(messages)],
			"issue_conversation": name,
			"whatsapp_contact": row.contact,
			"whatsapp_account": row.whatsapp_account,
			"issue_route_state": "Linked",
		},
		[
			"name",
			"creation",
			"type",
			"message_id",
			"reply_to_message_id",
			"attach",
			"reference_doctype",
			"reference_name",
		],
		as_dict=True,
		for_update=True,
	)
	if {x.name for x in found} != set(messages):
		deny()
	session_filters = {"issue_conversation": name, "status": ["in", ["Running", "Waiting"]]}
	if active_session:
		session_filters["name"] = ["!=", active_session]
	if frappe.db.exists("OneChat Flow Session", session_filters):
		frappe.throw(_("Stop the active conversation flow before splitting messages."))
	# A split must preserve quote/reaction integrity in both directions.
	ids = {item.message_id for item in found if item.message_id}
	if any(item.reply_to_message_id and item.reply_to_message_id not in ids for item in found):
		frappe.throw(_("Select the complete quoted-message chain before splitting."))
	if ids and frappe.db.exists(
		MESSAGE,
		{
			"whatsapp_contact": row.contact,
			"whatsapp_account": row.whatsapp_account,
			"reply_to_message_id": ["in", sorted(ids)],
			"name": ["not in", messages],
		},
	):
		frappe.throw(_("Select all replies and reactions to these messages before splitting."))
	for item in found:
		if item.attach and not frappe.db.exists(
			"File",
			{
				"file_url": item.attach,
				"is_private": 1,
				"attached_to_doctype": MESSAGE,
				"attached_to_name": item.name,
			},
		):
			frappe.throw(_("Messages with shared or conversation-level files cannot be split."))
	new = create(
		row.contact,
		row.whatsapp_account,
		subject,
		previous=name,
		assigned_to=row.assigned_to,
		team=row.team,
		assignment_source="split",
	)
	for msg in found:
		values = {"issue_conversation": new.name}
		if (msg.reference_doctype, msg.reference_name) == (ISSUE, name):
			values["reference_name"] = new.name
		frappe.db.set_value(MESSAGE, msg.name, values, update_modified=False)
	# The historical read frontier cannot identify which specific messages
	# were unread. Preserve a conservative unread count in each thread.
	for key in (name, new.name):
		items = frappe.db.get_values(
			MESSAGE,
			{"issue_conversation": key, "issue_route_state": "Linked"},
			["type", "creation", "source"],
			as_dict=True,
			for_update=True,
		)
		frappe.db.set_value(
			ISSUE,
			key,
			{
				"incoming_count": sum(x.type == "Incoming" for x in items),
				"agent_replies": sum(x.type == "Outgoing" and x.source == "Agent" for x in items),
				"bot_replies": sum(
					x.type == "Outgoing" and x.source in ("Bot", "Auto reply", "Away message") for x in items
				),
				"issue_unread_count": min(
					int(row.issue_unread_count or 0), sum(x.type == "Incoming" for x in items)
				),
				"issue_last_message_at": max((x.creation for x in items), default=None),
			},
			update_modified=False,
		)
	from onechat.inbox import issue_runtime

	for key in (name, new.name):
		issue_runtime.rebuild_clock(key, row.contact, row.whatsapp_account)
	from onechat.inbox.issue_activity import record

	record(row, "split")
	record(new, "split")
	visibility.invalidate_access([row.assigned_to])
	return new.name


def related_rows(row, actor):
	"""Only show candidate or related issues the caller can already access."""
	filters = {
		"contact": row.contact,
		"whatsapp_account": row.whatsapp_account,
		"issue_access_state": "Verified",
		"name": ["!=", row.name],
	}
	if not session.is_admin(actor):
		filters["assigned_to"] = actor
	return [
		{
			"name": item.name,
			"subject": item.subject,
			"status": item.status,
			"linked": item.name in (row.previous_conversation, row.related_conversation)
			or row.name in (item.previous_conversation, item.related_conversation),
		}
		for item in frappe.get_all(
			ISSUE, filters=filters, fields=FIELDS, order_by="opened_at desc,name desc", limit_page_length=100
		)
		if allowed(item, actor)
	]


def link_related(name, actor, target):
	if name == target:
		deny()
	row = read(name, actor)
	lock_contact(row.contact, row.whatsapp_account)
	row = read(name, actor, lock=True)
	other = read(target, actor)
	if (row.contact, row.whatsapp_account) != (other.contact, other.whatsapp_account):
		deny()
	other = read(target, actor, lock=True)
	if (row.contact, row.whatsapp_account) != (other.contact, other.whatsapp_account):
		deny()
	if row.issue_access_state != "Verified" or other.issue_access_state != "Verified":
		deny()
	# Related links never change ownership or merge history. Preserve an
	# existing explicit link rather than silently replacing it.
	if row.related_conversation and row.related_conversation != target:
		frappe.throw(_("This conversation already has a related conversation."))
	if row.related_conversation != target:
		frappe.db.set_value(ISSUE, name, "related_conversation", target, update_modified=False)
		from onechat.inbox.issue_activity import record

		record(row, "related", actor=actor)
	visibility.invalidate_access([actor, row.assigned_to, other.assigned_to])
