"""Defense in depth for conversation-scoped records and legacy readers.

Schema-aware so additive upgrades do not break the old inbox. A contact
with scoped issues or reviewed messages is no longer a legacy work item.
No live issue writer or provider adapter is activated by these hooks.
"""

import frappe
from frappe import _

from onechat.inbox import accounts
from onechat.inbox import issue_store as store
from onechat.workspace import numbers, session

READ = (None, "read", "select", "report", "export", "print")


def ready():
	return (
		frappe.db.has_column(store.ISSUE, "issue_access_state") is True
		and frappe.db.has_column(store.MESSAGE, "issue_route_state") is True
	)


def managed(contact):
	if not contact or not ready():
		return False
	return bool(
		frappe.db.exists(
			store.ISSUE, {"contact": contact, "issue_access_state": ["in", ["Review", "Verified"]]}
		)
		or frappe.db.exists(
			store.MESSAGE,
			{"whatsapp_contact": contact, "issue_route_state": ["in", ["Linked", "Review", "Control"]]},
		)
	)


def legacy_sql(field):
	if not ready():
		return ""
	return (
		f"not exists (select 1 from `tabOneChat Conversation` oc_issue where oc_issue.contact={field} "
		"and oc_issue.issue_access_state in ('Review','Verified')) and "
		f"not exists (select 1 from `tabOneChat Message` oc_msg where oc_msg.whatsapp_contact={field} "
		"and oc_msg.issue_route_state in ('Linked','Review','Control'))"
	)


def legacy_criterion(table):
	if not ready():
		return None
	issue = frappe.qb.DocType(store.ISSUE)
	msg = frappe.qb.DocType(store.MESSAGE)
	scoped = (
		frappe.qb.from_(issue)
		.select(issue.contact)
		.where(issue.contact.isnotnull() & issue.issue_access_state.isin(["Review", "Verified"]))
	)
	reviewed = (
		frappe.qb.from_(msg)
		.select(msg.whatsapp_contact)
		.where(msg.whatsapp_contact.isnotnull() & msg.issue_route_state.isin(["Linked", "Review", "Control"]))
	)
	return table.name.notin(scoped) & table.name.notin(reviewed)



def legacy_message_criterion(table):
	"""Return only unscoped messages belonging to legacy contacts."""
	if not ready():
		return None
	issue = frappe.qb.DocType(store.ISSUE)
	message = frappe.qb.DocType(store.MESSAGE)
	managed_contacts = (
		frappe.qb.from_(issue)
		.select(issue.contact)
		.where(issue.contact.isnotnull() & issue.issue_access_state.isin(["Review", "Verified"]))
	)
	reviewed_contacts = (
		frappe.qb.from_(message)
		.select(message.whatsapp_contact)
		.where(message.whatsapp_contact.isnotnull() & message.issue_route_state.isin(["Linked", "Review", "Control"]))
	)
	return (
		(table.issue_conversation.isnull() | (table.issue_conversation == ""))
		& (table.issue_route_state.isnull() | table.issue_route_state.notin(["Linked", "Review", "Control"]))
		& table.whatsapp_contact.notin(managed_contacts)
		& table.whatsapp_contact.notin(reviewed_contacts)
	)


def message_criterion(table, user=None):
	"""Return a QueryBuilder filter for legacy and issue-scoped message rows."""
	legacy = legacy_message_criterion(table)
	if legacy is None:
		return None
	user = user or frappe.session.user
	issue = frappe.qb.DocType(store.ISSUE)
	issue_scope = (
		(issue.name == table.issue_conversation)
		& (issue.contact == table.whatsapp_contact)
		& (issue.whatsapp_account == table.whatsapp_account)
		& issue.whatsapp_account.isnotnull()
		& (issue.whatsapp_account != "")
	)
	if not store.enabled_agent(user):
		issue_scope = issue_scope & (issue.name == "__no_issue__")
	else:
		if session.is_admin(user):
			issue_scope = issue_scope & issue.issue_access_state.isin(["Verified", "Review"])
		else:
			issue_scope = issue_scope & (issue.issue_access_state == "Verified") & (issue.assigned_to == user)
		hidden = set(numbers.hidden(user)) | accounts.blocked(user)
		if hidden:
			issue_scope = issue_scope & issue.whatsapp_account.notin(sorted(hidden))
	issue_rows = frappe.qb.from_(issue).select(issue.name).where(issue_scope)
	current = (table.issue_route_state == "Linked") & table.issue_conversation.isin(issue_rows)
	return legacy | current

def issue_predicate(alias, user, review=False):
	if not store.enabled_agent(user):
		return "1=0"
	clauses = [f"ifnull({alias}.whatsapp_account,'')!=''"]
	if not (review and session.is_admin(user)):
		clauses.append(f"{alias}.issue_access_state='Verified'")
		if not session.is_admin(user):
			clauses.append(f"{alias}.assigned_to={frappe.db.escape(user)}")
	hidden = set(numbers.hidden(user)) | accounts.blocked(user)
	if hidden:
		values = ", ".join(frappe.db.escape(a) for a in sorted(hidden))
		clauses.append(f"{alias}.whatsapp_account not in ({values})")
	return " and ".join(clauses)


def issue_query(user=None):
	user = user or frappe.session.user
	if not ready():
		return "1=0"
	return issue_predicate("`tabOneChat Conversation`", user, review=True)


def issue_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if not ready():
		return session.is_admin(user)
	# The trusted service owns assignment, status and linkage; direct
	# resource writes must not change the permission-bearing fields.
	if ptype not in READ:
		return False
	return store.allowed(doc, user)


def managed_for(doc, contact=None):
	"""Resolve issue-managed state once for all callbacks handling a message."""
	flags = getattr(doc, "flags", None) if doc is not None else None
	checked = flags.get("onechat_managed_contact_checked") if flags is not None else None
	if checked is not None:
		return bool(flags.get("onechat_managed_contact"))

	if not contact and doc is not None:
		contact = doc.get("whatsapp_contact")
		if not contact and doc.get("reference_doctype") == store.CONTACT:
			contact = doc.get("reference_name")
		if not contact:
			number = doc.get("to") or doc.get("from")
			if number:
				from onechat.inbox.conversations import find_contact

				contact = find_contact(number)

	if not contact:
		return False
	result = managed(contact)
	if flags is not None:
		flags.onechat_managed_contact_checked = True
		flags.onechat_managed_contact = bool(result)
	return bool(result)


def managed_number(number):
	"""Return whether a phone number belongs to an issue-managed contact."""
	if not number:
		return False
	from onechat.inbox.conversations import digits, find_contact

	key = digits(number) or str(number).strip()
	cache = getattr(frappe.local, "onechat_managed_number_cache", None)
	if cache is None:
		cache = {}
		frappe.local.onechat_managed_number_cache = cache
	if key in cache:
		return cache[key]

	contact = find_contact(number)
	result = bool(contact and managed(contact))
	cache[key] = result
	return result


def require_legacy_contact(contact, doc=None):
	"""Fail closed when a legacy contact-scoped integration targets an issue."""
	if managed_for(doc, contact):
		store.deny()
	return True


def prevent_legacy_write(doc, method=None):
	"""Reject old contact-scoped outgoing writers for issue-managed contacts."""
	if doc.get("type") != "Outgoing":
		return

	flags = getattr(doc, "flags", None)
	if flags is not None and flags.get("consent_message"):
		return

	if flags is not None and flags.get("onechat_issue_control_writer"):
		validate_control_message(doc)
		return

	if flags is not None and flags.get("onechat_issue_survey_writer"):
		from onechat.inbox.issue_survey import validate_writer
		validate_writer(doc)
		return

	if flags is not None and flags.get("onechat_issue_writer"):
		contact = doc.get("whatsapp_contact") or (
			doc.get("reference_name") if doc.get("reference_doctype") == store.CONTACT else None
		)
		issue_name = doc.get("issue_conversation")
		issue = (
			frappe.db.get_value(
				store.ISSUE,
				issue_name,
				["contact", "whatsapp_account", "issue_access_state", "status"],
				as_dict=True,
			)
			if issue_name
			else None
		)
		if (
			not issue
			or doc.get("issue_route_state") != "Linked"
			or issue.contact != contact
			or issue.whatsapp_account != doc.get("whatsapp_account")
			or issue.issue_access_state != "Verified"
			or issue.status == "Resolved"
		):
			store.deny()
		return

	require_legacy_contact(doc.get("whatsapp_contact"), doc)


def validate_control_message(doc):
	"""Allow only a genuine, pending issue-selector control message."""
	import json

	from frappe.utils import get_datetime, now_datetime

	from onechat.inbox import issue_selector as selector

	contact = doc.get("whatsapp_contact")
	account = doc.get("whatsapp_account")
	pending_name = doc.get("reference_name") if doc.get("reference_doctype") == store.MESSAGE else None
	if (
		doc.get("type") != "Outgoing"
		or doc.get("content_type") != "interactive"
		or doc.get("issue_route_state") != "Control"
		or not contact
		or not account
		or not pending_name
		or not managed(contact)
	):
		store.deny()
	pending = frappe.db.get_value(
		store.MESSAGE,
		pending_name,
		["type", "whatsapp_contact", "whatsapp_account", "issue_conversation", "issue_route_state", "is_reply"],
		as_dict=True,
	)
	if not pending or pending.type != "Incoming" or (pending.whatsapp_contact, pending.whatsapp_account) != (contact, account):
		store.deny()
	try:
		payload = json.loads(doc.get("buttons") or "{}") if isinstance(doc.get("buttons"), str) else doc.get("buttons")
	except (TypeError, ValueError):
		store.deny()
	options = payload.get("options") if isinstance(payload, dict) and payload.get("type") == "list" else None
	if not isinstance(options, list) or not 1 <= len(options) <= 10:
		store.deny()
	tokens = [row.get("id") for row in options if isinstance(row, dict)]
	if len(tokens) != len(options) or len(set(tokens)) != len(tokens) or not all(
		isinstance(token, str) and selector.TOKEN.fullmatch(token) for token in tokens
	):
		store.deny()
	keys = [selector.digest(token) for token in tokens]
	choices = frappe.get_all(
		selector.DOCTYPE,
		filters={"record_key": ["in", keys]},
		fields=["record_key", "contact", "account", "pending_message", "state", "expires_at", "navigation"],
	)
	if {row.record_key for row in choices} != set(keys) or any(
		(row.contact, row.account, row.pending_message, row.state) != (contact, account, pending_name, "Pending")
		or get_datetime(row.expires_at) <= now_datetime()
		for row in choices
	):
		store.deny()
	navigation = {bool(getattr(row, "navigation", False)) for row in choices}
	if len(navigation) != 1 or not selector.anchor_valid(pending, contact, account, navigation.pop()):
		store.deny()
	from onechat.inbox import contact_accounts

	window = next((x for x in contact_accounts.rows_of(contact) if x.account == account), None)
	if not window or not contact_accounts.window_open(window):
		store.deny()
	account_row = frappe.db.get_value("OneChat Account", account, ["status", "channel"], as_dict=True)
	contact_row = frappe.db.get_value(store.CONTACT, contact, ["mobile_no", "disable"], as_dict=True)
	if (
		not account_row
		or account_row.status != "Active"
		or account_row.channel != "WhatsApp"
		or not contact_row
		or contact_row.disable
		or not contact_row.mobile_no
		or doc.get("to") != contact_row.mobile_no
	):
		store.deny()


def message_scope(doc, user, ptype=None):
	"""None means legacy handling; False means fail closed."""
	if not ready():
		return None
	key = doc.get("issue_conversation")
	state = doc.get("issue_route_state")
	if not key and state not in ("Linked", "Review", "Control"):
		return False if managed(doc.get("whatsapp_contact")) else None
	if ptype not in READ or not key or state != "Linked":
		return False
	row = frappe.db.get_value(store.ISSUE, key, store.FIELDS, as_dict=True)
	return bool(
		row
		and row.contact == doc.get("whatsapp_contact")
		and row.whatsapp_account == doc.get("whatsapp_account")
		and store.allowed(row, user)
	)


def message_sql(user, legacy):
	if not ready():
		return legacy
	m = "`tabOneChat Message`"
	old = f"ifnull({m}.issue_conversation,'')='' and ifnull({m}.issue_route_state,'') not in ('Linked','Review','Control') and {legacy_sql(f'{m}.whatsapp_contact')}"
	if legacy:
		old += f" and ({legacy})"
	current = (
		f"{m}.issue_route_state='Linked' and exists (select 1 from `tabOneChat Conversation` oc_issue "
		f"where oc_issue.name={m}.issue_conversation and oc_issue.contact={m}.whatsapp_contact "
		f"and oc_issue.whatsapp_account={m}.whatsapp_account and {issue_predicate('oc_issue',user)})"
	)
	return f"(({old}) or ({current}))"


def note_scope(doc, user, ptype=None):
	if not ready() or frappe.db.has_column("OneChat Note", "issue_conversation") is not True:
		return None
	key = doc.get("issue_conversation")
	if not key:
		return (
			False
			if doc.get("reference_doctype") == store.CONTACT and managed(doc.get("reference_docname"))
			else None
		)
	if ptype not in READ:
		return False
	row = frappe.db.get_value(store.ISSUE, key, store.FIELDS, as_dict=True)
	return bool(
		row
		and doc.get("reference_doctype") == store.CONTACT
		and doc.get("reference_docname") == row.contact
		and store.allowed(row, user)
	)


def note_sql(user, legacy):
	if not ready() or frappe.db.has_column("OneChat Note", "issue_conversation") is not True:
		return legacy
	n = "`tabOneChat Note`"
	old = f"ifnull({n}.issue_conversation,'')='' and (ifnull({n}.reference_doctype,'')!='OneChat Contact' or ({legacy_sql(f'{n}.reference_docname')}))"
	if legacy:
		old += f" and ({legacy})"
	current = (
		f"{n}.reference_doctype='OneChat Contact' and exists (select 1 from `tabOneChat Conversation` oc_issue "
		f"where oc_issue.name={n}.issue_conversation and oc_issue.contact={n}.reference_docname "
		f"and {issue_predicate('oc_issue',user)})"
	)
	return f"(({old}) or ({current}))"


# These records can contain private workflow state, invitation metadata or
# agent notes. Direct resource/list access must never bypass issue ownership.
AUXILIARY = {
	"OneChat Flow Session": "whatsapp_account",
	"OneChat Call Invitation": "account",
	"OneChat Action Log": None,
	"OneChat Reminder": None,
}


def aux_scope(doc, user, ptype=None):
	if not ready() or not doc or doc.get("doctype") not in AUXILIARY:
		return None
	key = doc.get("issue_conversation")
	contact = doc.get("contact")
	if not key:
		return False if managed(contact) else None
	if ptype not in READ:
		return False
	row = frappe.db.get_value(store.ISSUE, key, store.FIELDS, as_dict=True)
	account_field = AUXILIARY[doc.get("doctype")]
	if not row or row.contact != contact or (account_field and row.whatsapp_account != doc.get(account_field)):
		return False
	if not store.allowed(row, user):
		return False
	# Session JSON and logs are administrative data, not agent chat history.
	if doc.get("doctype") != "OneChat Reminder":
		return session.is_admin(user)
	return session.is_admin(user) or doc.get("user") == user


def aux_permission(doc, ptype=None, user=None, debug=False):
	return aux_scope(doc, user or frappe.session.user, ptype)


def aux_query(doctype, user=None):
	if not ready() or frappe.db.has_column(doctype, "issue_conversation") is not True:
		return ""
	user = user or frappe.session.user
	t = f"`tab{doctype}`"
	old = f"ifnull({t}.issue_conversation,'')='' and ({legacy_sql(f'{t}.contact')})"
	if not session.is_admin(user):
		if doctype != "OneChat Reminder":
			return old
		old += f" and {t}.user={frappe.db.escape(user)}"
	account_field = AUXILIARY[doctype]
	account = f" and oc_issue.whatsapp_account={t}.{account_field}" if account_field else ""
	owner = ""
	if doctype == "OneChat Reminder" and not session.is_admin(user):
		owner = f" and {t}.user={frappe.db.escape(user)}"
	current = (f"exists (select 1 from `tabOneChat Conversation` oc_issue "
		f"where oc_issue.name={t}.issue_conversation and oc_issue.contact={t}.contact{account}"
		f" and {issue_predicate('oc_issue',user)}){owner}")
	return f"(({old}) or ({current}))"


def flow_session_query(user=None):
	return aux_query("OneChat Flow Session", user)


def call_invitation_query(user=None):
	return aux_query("OneChat Call Invitation", user)


def action_log_query(user=None):
	return aux_query("OneChat Action Log", user)


def reminder_query(user=None):
	return aux_query("OneChat Reminder", user)


def execution_log_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if not ready() or not doc or not managed(doc.get("contact")):
		return None
	if ptype not in READ or not session.is_admin(user):
		return False
	rows = frappe.get_all("OneChat Flow Session", filters={"execution_log": doc.name, "contact": doc.get("contact")},
		fields=["contact", "whatsapp_account", "issue_conversation"], limit_page_length=2)
	if len(rows) != 1:
		return False
	rows[0]["doctype"] = "OneChat Flow Session"
	return aux_scope(rows[0], user, ptype) is True


def execution_log_query(user=None):
	user = user or frappe.session.user
	if not ready():
		return ""
	t = "`tabAutomation Execution Log`"
	old = legacy_sql(f"{t}.contact")
	if not session.is_admin(user):
		return old
	current = (f"exists (select 1 from `tabOneChat Flow Session` oc_session "
		f"join `tabOneChat Conversation` oc_issue on oc_issue.name=oc_session.issue_conversation "
		f"where oc_session.execution_log={t}.name and oc_session.contact={t}.contact "
		f"and oc_issue.contact=oc_session.contact and oc_issue.whatsapp_account=oc_session.whatsapp_account "
		f"and {issue_predicate('oc_issue', user)})")
	return f"(({old}) or ({current}))"


def file_scope(doc, user, ptype=None):
	if not ready():
		return None
	dt, name = doc.get("attached_to_doctype"), doc.get("attached_to_name")
	if dt in (*AUXILIARY, "Automation Execution Log", "OneChat Voice Call") and name and scoped_reference(dt, name):
		return False
	if dt == store.MESSAGE and name:
		row = frappe.db.get_value(
			store.MESSAGE,
			name,
			["issue_conversation", "issue_route_state", "whatsapp_contact", "whatsapp_account"],
			as_dict=True,
		)
		return message_scope(row, user, ptype) if row else False
	if dt == "OneChat Note" and name:
		row = frappe.db.get_value(
			dt, name, ["issue_conversation", "reference_doctype", "reference_docname"], as_dict=True
		)
		return note_scope(row, user, ptype) if row else False
	if dt == store.CONTACT and managed(name):
		return False
	if dt == store.ISSUE and name:
		row = frappe.db.get_value(dt, name, store.FIELDS, as_dict=True)
		return bool(ptype in READ and row and store.allowed(row, user))
	return None


def file_permission(doc, ptype=None, user=None, debug=False):
	result = file_scope(doc, user or frappe.session.user, ptype)
	# Frappe's controller hook can only deny; True does not bypass role/share
	# permissions. For legacy files, let the normal File permission checks run.
	return result is not False



def call_query(user=None):
	"""Hide legacy call records for contacts managed through issues."""
	if not ready():
		return None
	return legacy_sql("`tabOneChat Voice Call`.`contact`")


def call_permission(doc, user=None, ptype=None):
	if not ready() or ptype not in READ:
		return None
	contact = doc.get("contact")
	if contact and managed(contact):
		return False
	return None

def file_query(user=None):
	user = user or frappe.session.user
	if not ready() or frappe.db.has_column("OneChat Note", "issue_conversation") is not True:
		return ""
	f = "`tabFile`"
	m = "oc_file_msg"
	n = "oc_file_note"
	old_message = legacy_sql(f"{m}.whatsapp_contact")
	old_note = legacy_sql(f"{n}.reference_docname")
	issue = issue_predicate("oc_issue", user)
	return (
		f"({f}.attached_to_doctype is null or {f}.attached_to_doctype not in ('OneChat Message','OneChat Note','OneChat Contact','OneChat Conversation','OneChat Flow Session','OneChat Call Invitation','OneChat Action Log','OneChat Reminder','Automation Execution Log','OneChat Voice Call')"
		f" or ({f}.attached_to_doctype='OneChat Contact' and {legacy_sql(f'{f}.attached_to_name')})"
		f" or ({f}.attached_to_doctype='OneChat Conversation' and exists (select 1 from `tabOneChat Conversation` oc_issue where oc_issue.name={f}.attached_to_name and {issue}))"
		f" or ({f}.attached_to_doctype='OneChat Message' and exists (select 1 from `tabOneChat Message` {m} where {m}.name={f}.attached_to_name and "
		f"((ifnull({m}.issue_conversation,'')='' and ifnull({m}.issue_route_state,'') not in ('Linked','Review','Control') and {old_message}) or "
		f"({m}.issue_route_state='Linked' and exists (select 1 from `tabOneChat Conversation` oc_issue where oc_issue.name={m}.issue_conversation and oc_issue.contact={m}.whatsapp_contact and oc_issue.whatsapp_account={m}.whatsapp_account and {issue})))))"
		f" or ({f}.attached_to_doctype='OneChat Note' and exists (select 1 from `tabOneChat Note` {n} where {n}.name={f}.attached_to_name and "
		f"((ifnull({n}.issue_conversation,'')='' and ({n}.reference_doctype!='OneChat Contact' or {old_note})) or "
		f"exists (select 1 from `tabOneChat Conversation` oc_issue where oc_issue.name={n}.issue_conversation and {n}.reference_doctype='OneChat Contact' and oc_issue.contact={n}.reference_docname and {issue})))))"
	)


def scoped_reference(doctype, name):
	"""Whether a share could bypass the scoped controller permission."""
	if not ready() or not name:
		return False
	if doctype == store.ISSUE:
		return bool(frappe.db.exists(store.ISSUE, name))
	if doctype in AUXILIARY and frappe.db.has_column(doctype, "issue_conversation") is True:
		row = frappe.db.get_value(doctype, name, ["contact", "issue_conversation"], as_dict=True)
		return bool(row and (row.issue_conversation or managed(row.contact)))
	if doctype in ("OneChat Voice Call", "Automation Execution Log"):
		return managed(frappe.db.get_value(doctype, name, "contact"))
	if doctype == store.CONTACT:
		return managed(name)
	if doctype == store.MESSAGE:
		row = frappe.db.get_value(
			doctype, name, ["issue_conversation", "issue_route_state", "whatsapp_contact"], as_dict=True
		)
		return bool(
			row
			and (
				row.issue_conversation
				or row.issue_route_state in ("Review", "Linked", "Control")
				or managed(row.whatsapp_contact)
			)
		)
	if doctype == "OneChat Note":
		if frappe.db.has_column(doctype, "issue_conversation") is not True:
			return False
		row = frappe.db.get_value(
			doctype, name, ["issue_conversation", "reference_doctype", "reference_docname"], as_dict=True
		)
		return bool(
			row
			and (
				row.issue_conversation
				or (row.reference_doctype == store.CONTACT and managed(row.reference_docname))
			)
		)
	if doctype == "File":
		row = frappe.db.get_value("File", name, ["attached_to_doctype", "attached_to_name"], as_dict=True)
		return bool(
			row
			and row.attached_to_doctype != "File"
			and scoped_reference(row.attached_to_doctype, row.attached_to_name)
		)
	return False


def prevent_share(doc, method=None):
	if scoped_reference(doc.share_doctype, doc.share_name):
		frappe.throw(
			_("Conversation access follows assignment, not document sharing."), frappe.PermissionError
		)


def force_private_scoped_file(doc, method=None):
	"""Never create or update a publicly served file for scoped conversation data."""
	if scoped_reference(doc.get("attached_to_doctype"), doc.get("attached_to_name")):
		doc.is_private = 1


def cutover_inventory():
	"""Maintenance preflight only; no deletion or storage changes.
	Existing explicit shares and publicly served files are separate release blockers.
	"""
	session.require_admin()
	if not ready():
		store.deny()
	shares = frappe.get_all(
		"DocShare",
		filters={
			"share_doctype": ["in", [store.ISSUE, store.CONTACT, store.MESSAGE, "OneChat Note", "OneChat Voice Call", "Automation Execution Log", "File", *AUXILIARY]]
		},
		fields=["share_doctype", "share_name"],
		limit_page_length=0,
	)
	files = frappe.get_all(
		"File",
		filters={"attached_to_doctype": ["in", [store.ISSUE, store.CONTACT, store.MESSAGE, "OneChat Note", "OneChat Voice Call", "Automation Execution Log", *AUXILIARY]]},
		fields=["name", "attached_to_doctype", "attached_to_name", "is_private"],
		limit_page_length=0,
	)
	return {
		"scoped_shares": sum(scoped_reference(x.share_doctype, x.share_name) for x in shares),
		"scoped_public_files": sum(
			not x.is_private and scoped_reference(x.attached_to_doctype, x.attached_to_name) for x in files
		),
	}
