"""Issue-scoped conversation workspace API.

Every endpoint rechecks issue access. Message history, assignment and sends
are scoped to the exact issue; no contact-wide history projection is used.
"""

import frappe
from frappe import _

from onechat.inbox import issue_security as security
from onechat.inbox import issue_store as store
from onechat.workspace import session


def guard():
	session.require_app_user()
	if not security.ready():
		store.deny()
	session.require_read(store.ISSUE)
	return frappe.session.user


@frappe.whitelist(methods=["POST"])
def list_issues(status: str = "Open", start: str | int = 0, limit: str | int = 30, view: str = "all", search: str = ""):
	user = guard()
	session.require_read(store.MESSAGE)
	if status not in ("All", "Open", "Pending", "Resolved") or view not in ("all", "mine", "unread"):
		store.deny()
	try:
		start = max(0, min(5000, int(start)))
		limit = min(100, max(1, int(limit)))
	except (TypeError, ValueError):
		store.deny()
	return {"rows": store.list_issues(user, limit, start, status, verified_only=True, view=view, search=search.strip()[:100])}


@frappe.whitelist(methods=["POST"])
def thread(name: str, limit: str | int = 40, before: str | None = None):
	user = guard()
	session.require_read(store.MESSAGE)
	row = store.read(name, user)
	if row.issue_access_state != "Verified":
		store.deny()
	try:
		limit = min(100, max(1, int(limit)))
	except (ValueError, TypeError):
		store.deny()
	return {
		"conversation": store.project(row, user),
		"messages": store.message_rows(name, user, limit, before),
	}


@frappe.whitelist(methods=["POST"])
def can_alert(name: str):
	user = guard()
	if not isinstance(name, str) or not 0 < len(name) <= 140:
		return False
	row = frappe.db.get_value(store.ISSUE, name, store.FIELDS, as_dict=True)
	return store.allowed(row, user, alert=True)


def _send_guard(name):
	user = guard()
	row = store.read(name, user, lock=True)
	# Read-only supervisor access must not become write access. The active
	# assignee is the only person allowed to send from this issue.
	if row.issue_access_state != "Verified" or row.status == "Resolved" or row.assigned_to != user:
		store.deny()
	store.lock_contact(row.contact, row.whatsapp_account)
	row = store.read(name, user, lock=True)
	if row.issue_access_state != "Verified" or row.status == "Resolved" or row.assigned_to != user:
		store.deny()
	return user, row


def _outgoing(row, *, message="", attach=None, content_type="text", reply_to=None,
		message_type="Manual", template=None, parameters=None):
	from onechat.inbox import accounts, contact_accounts

	if not accounts.can_use(row.whatsapp_account):
		store.deny()
	if frappe.db.get_value("OneChat Account", row.whatsapp_account, "channel") == "Instagram":
		store.deny()
	if message_type != "Template":
		account_window = next(
			(x for x in contact_accounts.rows_of(row.contact) if x.account == row.whatsapp_account), None
		)
		if not account_window or not contact_accounts.window_open(account_window):
			frappe.throw(_("The 24-hour reply window is closed or cannot be verified. Send an approved template instead."))
	contact = frappe.db.get_value(store.CONTACT, row.contact, ["mobile_no", "disable"], as_dict=True)
	if not contact or contact.disable or not contact.mobile_no:
		store.deny()
	if not (message or attach or template):
		frappe.throw(_("Write a message or attach a file."))

	quoted = None
	if reply_to:
		quoted = frappe.db.get_value(
			store.MESSAGE,
			reply_to,
			["name", "message_id", "issue_conversation", "issue_route_state", "whatsapp_contact", "whatsapp_account"],
			as_dict=True,
		)
		if (
			not quoted
			or quoted.issue_conversation != row.name
			or quoted.issue_route_state != "Linked"
			or quoted.whatsapp_contact != row.contact
			or quoted.whatsapp_account != row.whatsapp_account
			or not quoted.message_id
		):
			store.deny()

	if attach:
		file = frappe.db.get_value("File", {"file_url": attach}, ["name", "is_private", "attached_to_doctype", "attached_to_name"], as_dict=True)
		if not file or not file.is_private or (file.attached_to_doctype, file.attached_to_name) != (store.ISSUE, row.name):
			store.deny()

	doc = frappe.new_doc(store.MESSAGE)
	doc.update({
		"type": "Outgoing",
		"whatsapp_contact": row.contact,
		"whatsapp_account": row.whatsapp_account,
		"issue_conversation": row.name,
		"issue_route_state": "Linked",
		"reference_doctype": store.ISSUE,
		"reference_name": row.name,
		"message_type": message_type,
		"source": "Agent",
		"to": contact.mobile_no,
		"message": message or ("Template message" if template else ""),
		"attach": attach,
		"content_type": content_type,
	})
	if quoted:
		doc.is_reply = 1
		doc.reply_to_message_id = quoted.message_id
	if template:
		doc.use_template = 1
		doc.template = template
		if parameters:
			values = frappe.parse_json(parameters) if isinstance(parameters, str) else parameters
			doc.body_param = frappe.as_json({str(i): value for i, value in enumerate(values or [], start=1)})
	doc.flags.onechat_issue_writer = True
	doc.insert(ignore_permissions=True)
	from onechat.automation import engine

	engine.stop_for_issue_agent(row.name)
	frappe.db.set_value(
		store.ISSUE,
		row.name,
		{"issue_last_message_at": doc.creation, "agent_replies": int(frappe.db.get_value(store.ISSUE, row.name, "agent_replies") or 0) + 1},
		update_modified=False,
	)
	return {"name": doc.name, "status": doc.status, "content_type": doc.content_type, "message": doc.message,
		"creation": doc.creation, "reply_to_message_id": doc.reply_to_message_id}


@frappe.whitelist(methods=["POST"])
def send(name: str, message: str = "", attach: str | None = None, content_type: str = "text", reply_to: str | None = None):
	_, row = _send_guard(name)
	if content_type not in ("text", "image", "video", "audio", "document"):
		store.deny()
	if not isinstance(message, str) or len(message) > 4096:
		store.deny()
	if (content_type == "text" and attach) or (content_type != "text" and not attach):
		frappe.throw(_("Choose a valid message attachment and content type."))
	return {"message": _outgoing(row, message=message, attach=attach, content_type=content_type, reply_to=reply_to)}


@frappe.whitelist(methods=["POST"])
def send_template(name: str, template: str, parameters=None):
	_, row = _send_guard(name)
	if not isinstance(template, str) or not template.strip() or len(template) > 140:
		store.deny()
	return {"message": _outgoing(row, template=template.strip(), parameters=parameters, message_type="Template")}


@frappe.whitelist(methods=["POST"])
def agents(name: str):
	user = guard()
	row = store.read(name, user)
	if not session.is_admin(user) and row.assigned_to != user:
		store.deny()
	team_members = set()
	if row.team:
		team_members = set(
			frappe.get_all(
				"OneChat Team Member",
				filters={"parenttype": "OneChat Team", "parent": row.team},
				pluck="user",
			)
		)
		if not team_members:
			return []
	result = []
	for agent in frappe.get_all(
		"OneChat User", filters={"enabled": 1}, fields=["user", "full_name", "availability"]
	):
		if team_members and agent.user not in team_members:
			continue
		if not store.enabled_agent(agent.user) or not store.account_allowed(row.whatsapp_account, agent.user):
			continue
		result.append({"value": agent.user, "label": agent.full_name or agent.user, "availability": agent.availability})
	return result


@frappe.whitelist(methods=["POST"])
def assign(name: str, owner: str | None = None):
	user = guard()
	if owner is not None and (not isinstance(owner, str) or not 0 < len(owner) <= 140):
		store.deny()
	row = store.read(name, user)
	if not session.is_admin(user) and row.assigned_to != user:
		store.deny()
	store.set_owner(name, user, owner, row.team)
	updated = store.read(name, user)
	return {"conversation": store.project(updated, user)}
