"""Staged conversation-scoped persistence. No public RPCs or webhook cutover.

Only use inside a trusted transaction after message/contact/account identity
has been established. Existing contact-centric hooks are deliberately not
changed in this foundation branch; they must be retired before activation.
"""

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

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
	"opened_at",
	"resolved_at",
	"previous_conversation",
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
	return alertable(**args) if alert else readable(**args, supervisor=session.is_admin(user))


def read(name, user, lock=False):
	if not isinstance(name, str) or not 0 < len(name) <= 140:
		deny()
	row = frappe.db.get_value(ISSUE, name, FIELDS, as_dict=True, for_update=lock)
	if not allowed(row, user):
		deny()
	return row


def list_issues(user, limit=30, start=0, status=None, verified_only=False, view="all", search=""):
	if not enabled_agent(user):
		deny()
	limit = min(100, max(1, int(limit)))
	start = max(0, min(5000, int(start)))
	filters = {"issue_access_state": "Verified"} if verified_only else {}
	if not session.is_admin(user):
		filters.update(assigned_to=user, issue_access_state="Verified")
	hidden = set(numbers.hidden(user)) | accounts.blocked(user)
	if hidden:
		filters["whatsapp_account"] = ["not in", sorted(hidden)]
	if status in ("Open", "Pending", "Resolved"):
		filters["status"] = status
	if view == "mine":
		filters["assigned_to"] = user
	elif view == "unread":
		filters["issue_unread_count"] = [">", 0]
	or_filters = None
	if search:
		term = "%" + search[:100] + "%"
		found = frappe.get_all(CONTACT, or_filters={"contact_name": ["like", term], "mobile_no": ["like", term]}, pluck="name", limit_page_length=500)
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
	# Identity-only projection; never import contact-wide previews/notes.
	value["contact_name"] = frappe.db.get_value(CONTACT, row.contact, "contact_name") or row.contact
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
	previous = value.get("previous_conversation")
	if previous:
		prior = frappe.db.get_value(ISSUE, previous, FIELDS, as_dict=True)
		if not allowed(prior, user):
			value["previous_conversation"] = None
	return value


def message_rows(name, user, limit=40, before=None):
	row = read(name, user)
	filters = {
		"issue_conversation": name,
		"whatsapp_contact": row.contact,
		"whatsapp_account": row.whatsapp_account,
		"issue_route_state": "Linked",
	}
	if before:
		filters["creation"] = ["<", get_datetime(before)]
	return frappe.get_all(
		MESSAGE,
		filters=filters,
		fields=["name", "type", "content_type", "message", "status", "creation", "source"],
		order_by="creation desc,name desc",
		limit_page_length=min(100, max(1, int(limit))),
	)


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


def create(contact, account, subject, *, previous=None, assigned_to=None, team=None):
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
	return frappe.get_doc(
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
	frappe.db.set_value(ISSUE, name, {"assigned_to": new_owner, "team": team}, update_modified=False)
	# Old owner and new owner receive identifier-free invalidation only.
	visibility.invalidate_access([row.assigned_to, new_owner])


def resolve(name, actor):
	row = read(name, actor)
	lock_contact(row.contact, row.whatsapp_account)
	row = read(name, actor, lock=True)
	if row.issue_access_state != "Verified":
		deny()
	if row.status == "Resolved":
		return
	frappe.db.set_value(
		ISSUE,
		name,
		{
			"status": "Resolved",
			"resolved_by": actor,
			"resolved_at": now_datetime(),
			"issue_sla_due_at": None,
			"issue_bot_session": None,
		},
		update_modified=False,
	)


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
		["name", "contact", "whatsapp_account", "opened_at", "resolved_at", "status", "issue_bot_session"],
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
	choose_existing = bool(fresh_greeting and len(active) == 1)
	if choose_existing and active[0].issue_bot_session:
		session = frappe.db.get_value(
			"OneChat Flow Session", active[0].issue_bot_session,
			["status", "issue_conversation", "contact", "whatsapp_account"], as_dict=True,
		)
		if session and session.status in ("Waiting", "Running") and (
			session.issue_conversation, session.contact, session.whatsapp_account
		) == (active[0].name, msg.whatsapp_contact, msg.whatsapp_account):
			choose_existing = False
	decision = decide(
		msg.whatsapp_contact, msg.whatsapp_account, issues, reply=reply, explicit=explicit,
		new=new, choose_existing=choose_existing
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
	frappe.db.set_value(ISSUE, name, "subject", subject.strip(), update_modified=False)


def split(name, actor, subject, messages):
	"""Explicitly move selected messages to a new issue, never copy history.
	Staged only: quote/attachment/report projections must use the issue link
	before exposing this as an agent action.
	"""
	if (
		not isinstance(messages, list)
		or not 1 <= len(messages) <= 100
		or len(set(messages)) != len(messages)
		or not all(isinstance(k, str) and 0 < len(k) <= 140 for k in messages)
	):
		deny()
	row = read(name, actor)
	lock_contact(row.contact, row.whatsapp_account)
	row = read(name, actor, lock=True)
	if row.issue_access_state != "Verified" or row.status == "Resolved":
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
		["name", "creation", "type"],
		as_dict=True,
		for_update=True,
	)
	if {x.name for x in found} != set(messages):
		deny()
	new = create(
		row.contact, row.whatsapp_account, subject, previous=name, assigned_to=row.assigned_to, team=row.team
	)
	for msg in found:
		frappe.db.set_value(MESSAGE, msg.name, "issue_conversation", new.name, update_modified=False)
	# The historical read frontier is not copied. Recompute message totals;
	# unread state on the new issue is explicitly zero pending a read policy.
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
				"issue_unread_count": 0,
				"issue_last_message_at": max((x.creation for x in items), default=None),
			},
			update_modified=False,
		)
	visibility.invalidate_access([row.assigned_to])
	return new.name
