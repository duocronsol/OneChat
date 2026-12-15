import frappe
from frappe import _
from frappe.query_builder.functions import IfNull

from onechat.inbox import accounts
from onechat.workspace import numbers
from onechat.workspace.session import can_use_app, is_admin

CONTACT = "OneChat Contact"
SETTINGS = "OneChat Settings"
MEMBER = "OneChat Team Member"
ALL = "All conversations"
TEAM = "Team conversations"
OWN = "Own conversations"
MODES = (ALL, TEAM, OWN)


def mode():
	value = getattr(frappe.local, "onechat_visibility_mode", None)
	if value is None:
		if frappe.get_meta(SETTINGS).has_field("agent_visibility"):
			value = frappe.db.get_single_value(SETTINGS, "agent_visibility")
		value = value if value in MODES else OWN
		frappe.local.onechat_visibility_mode = value
	return value


def restricted(user=None, teams=None):
	user = user or frappe.session.user
	if user == "Guest":
		return True
	if user == "Administrator" or is_admin(user):
		return False
	return mode() != ALL or bool(accounts.blocked(user, teams))


def teams_of(user):
	return frappe.get_all(
		MEMBER, filters={"parenttype": "OneChat Team", "user": user}, pluck="parent", distinct=True
	)


def rule(user=None, teams=None):
	user = user or frappe.session.user
	if user == "Guest" or not can_use_app(user):
		return {"denied": True}
	if user == "Administrator" or is_admin(user):
		return None
	teams = teams_of(user) if teams is None else teams
	if not restricted(user, teams):
		return None
	return {
		"user": user,
		"teams": teams,
		"team_wide": mode() == TEAM,
		"everyone": mode() == ALL,
		"blocked": sorted(accounts.blocked(user, teams)),
	}


def criterion(table, user=None):
	scope = rule(user)
	if not scope:
		return None
	if scope.get("denied"):
		return table.name == ""
	condition = None
	if not scope["everyone"]:
		teams = scope["teams"]
		unassigned = IfNull(table.assigned_to, "") == ""
		pool = (
			unassigned & ((IfNull(table.team, "") == "") | table.team.isin(teams))
			if teams
			else unassigned & (IfNull(table.team, "") == "")
		)
		condition = table.assigned_to == scope["user"]
		if scope["team_wide"]:
			condition = condition | pool
		if scope["team_wide"] and teams:
			condition = condition | table.team.isin(teams)
	if scope["blocked"]:
		number = (IfNull(table.whatsapp_account, "") == "") | table.whatsapp_account.notin(scope["blocked"])
		condition = number if condition is None else condition & number
	return condition


def shown(table, user=None):
	from onechat.inbox.issue_security import legacy_criterion

	condition = None
	for part in (criterion(table, user), numbers.contact_condition(table, user), legacy_criterion(table)):
		if part is not None:
			condition = part if condition is None else condition & part
	return condition


def allowed(row, user=None, teams=None):
	scope = rule(user, teams)
	if scope and scope.get("denied"):
		return False
	if not row:
		return False
	if not scope:
		return True
	if row.get("whatsapp_account") in scope["blocked"]:
		return False
	if scope["everyone"]:
		return True
	assigned, team = row.get("assigned_to"), row.get("team")
	if assigned == scope["user"]:
		return True
	if scope["team_wide"] and not assigned and (not team or team in scope["teams"]):
		return True
	return bool(scope["team_wide"] and team and team in scope["teams"])


def can_see(contact, user=None):
	from onechat.inbox.issue_security import managed

	if managed(contact):
		return False
	row = frappe.db.get_value(CONTACT, contact, ["assigned_to", "team", "whatsapp_account"], as_dict=True)
	return allowed(row, user)


def check(contact):
	if contact and not can_see(contact):
		frappe.throw(_("This conversation is assigned to someone else."), frappe.PermissionError)
	if contact:
		from onechat.workspace.session import require_read

		require_read(CONTACT, contact)


def sql_condition(user):
	scope = rule(user)
	if not scope:
		return ""
	if scope.get("denied"):
		return "1=0"
	table = f"`tab{CONTACT}`"
	conditions = []
	if not scope["everyone"]:
		me = frappe.db.escape(scope["user"])
		teams = ", ".join(frappe.db.escape(team) for team in scope["teams"])
		unassigned = f"ifnull({table}.assigned_to, '') = ''"
		no_team = f"ifnull({table}.team, '') = ''"
		pool = (
			f"({unassigned} and ({no_team} or {table}.team in ({teams})))"
			if teams
			else f"({unassigned} and {no_team})"
		)
		parts = [f"{table}.assigned_to = {me}"]
		if scope["team_wide"]:
			parts.append(pool)
		if scope["team_wide"] and teams:
			parts.append(f"{table}.team in ({teams})")
		conditions.append("(" + " or ".join(parts) + ")")
	if scope["blocked"]:
		numbers = ", ".join(frappe.db.escape(account) for account in scope["blocked"])
		conditions.append(
			f"(ifnull({table}.whatsapp_account, '') = '' or {table}.whatsapp_account not in ({numbers}))"
		)
	return "(" + " and ".join(conditions) + ")"


def contact_query(user=None):
	user = user or frappe.session.user
	from onechat.inbox.issue_security import legacy_sql

	return " and ".join(
		part
		for part in (sql_condition(user), numbers.contact_sql(user), legacy_sql("`tabOneChat Contact`.name"))
		if part
	)


def message_query(user=None):
	user = user or frappe.session.user
	if not can_use_app(user):
		return "1=0"
	condition = " and ".join(part for part in (sql_condition(user), numbers.contact_sql(user)) if part)
	parts = []
	if condition:
		parts.append(
			f"`tabOneChat Message`.whatsapp_contact in (select `tab{CONTACT}`.name from `tab{CONTACT}` where {condition})"
		)
	blocked = accounts.blocked(user)
	if blocked:
		parts.append(numbers.excluded_sql("OneChat Message", "whatsapp_account", sorted(blocked)))
	from onechat.inbox.issue_security import message_sql

	return message_sql(user, " and ".join(parts))


def note_query(user=None):
	user = user or frappe.session.user
	if not can_use_app(user):
		return "1=0"
	condition = " and ".join(part for part in (sql_condition(user), numbers.contact_sql(user)) if part)
	from onechat.inbox.issue_security import note_sql

	if not condition:
		return note_sql(user, "")
	return note_sql(
		user,
		(
			f"(ifnull(`tabOneChat Note`.reference_doctype, '') != {frappe.db.escape(CONTACT)}"
			f" or `tabOneChat Note`.reference_docname in (select `tab{CONTACT}`.name from `tab{CONTACT}` where {condition}))"
		),
	)


def contact_permission(doc, ptype=None, user=None, debug=False):
	from onechat.inbox.issue_security import managed

	return not managed(doc.name) and allowed(doc, user)


def message_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	from onechat.inbox.issue_security import message_scope

	scope = message_scope(doc, user, ptype)
	if scope is not None:
		return scope
	return bool(
		can_use_app(user)
		and accounts.can_use(doc.get("whatsapp_account"), user)
		and (not doc.get("whatsapp_contact") or recipient(doc.whatsapp_contact, user))
	)


def note_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	from onechat.inbox.issue_security import note_scope

	scope = note_scope(doc, user, ptype)
	if scope is not None:
		return scope
	return bool(
		can_use_app(user)
		and (doc.get("reference_doctype") != CONTACT or recipient(doc.reference_docname, user))
	)


def recipient(contact, user):
	"""Actual access, not a caller-provided team or a browser preference."""
	from onechat.workspace.session import can_read

	return bool(user and can_use_app(user) and can_see(contact, user) and can_read(CONTACT, contact, user))


def assigned_recipient(contact, user):
	"""Notification authority is independent of supervisory read access."""
	return bool(
		user
		and contact
		and frappe.db.get_value(CONTACT, contact, "assigned_to") == user
		and recipient(contact, user)
	)


@frappe.whitelist(methods=["POST"])
def can_alert(contact: str):
	from onechat.workspace.session import require_app_user

	require_app_user()
	return bool(
		isinstance(contact, str)
		and 0 < len(contact) <= 140
		and assigned_recipient(contact, frappe.session.user)
	)


def app_users():
	return frappe.get_all("OneChat User", filters={"enabled": 1}, pluck="user")


def audience(contact):
	from onechat.inbox.issue_security import managed

	if managed(contact):
		return [], app_users()
	from onechat.workspace.session import can_read

	row = frappe.db.get_value(CONTACT, contact, ["assigned_to", "team", "whatsapp_account"], as_dict=True)
	memberships = {}
	for member in frappe.get_all(MEMBER, filters={"parenttype": "OneChat Team"}, fields=["user", "parent"]):
		memberships.setdefault(member.user, []).append(member.parent)
	seeing, hidden = [], []
	for user in app_users():
		if not can_use_app(user):
			continue
		(
			seeing
			if allowed(row, user, memberships.get(user, [])) and can_read(CONTACT, contact, user)
			else hidden
		).append(user)
	return seeing, hidden


def broadcast(
	event,
	payload,
	contact,
	room,
	removed=None,
	after_commit=True,
	account=None,
	source_doctype=None,
	source_name=None,
):
	"""Never publish private contact content to a shared room or hidden users.

	For restricted multi-account contacts, use an identifier-free refresh
	instead of forwarding a snapshot containing a different account's data.
	"""
	from onechat.workspace.session import can_read

	seeing, hidden = audience(contact)
	for user in seeing:
		blocked = accounts.blocked(user)
		if account and account in blocked:
			continue
		if blocked or (
			source_doctype and (not source_name or not can_read(source_doctype, source_name, user))
		):
			frappe.publish_realtime("onechat_access_changed", {}, user=user, after_commit=after_commit)
			continue
		frappe.publish_realtime(event, payload, user=user, after_commit=after_commit)
	if removed is not None:
		for user in hidden:
			frappe.publish_realtime("onechat_access_changed", {}, user=user, after_commit=after_commit)


@frappe.whitelist(methods=["POST"])
def visible_contacts(names: list[str] | str):
	from onechat.workspace.session import require_app_user

	require_app_user()
	if isinstance(names, str):
		names = frappe.parse_json(names)
	if (
		not isinstance(names, list)
		or len(names) > 200
		or not all(isinstance(n, str) and 0 < len(n) <= 140 for n in names)
	):
		frappe.throw(_("Invalid conversation list."))
	return {"names": [name for name in dict.fromkeys(names) if recipient(name, frappe.session.user)]}


def invalidate_access(users=None):
	"""Identifier-free invalidation after permission changes."""
	for user in set(users if users is not None else app_users()):
		if user and user != "Guest":
			frappe.publish_realtime("onechat_access_changed", {}, user=user, after_commit=True)
