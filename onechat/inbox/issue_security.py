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


def file_scope(doc, user, ptype=None):
	if not ready():
		return None
	dt, name = doc.get("attached_to_doctype"), doc.get("attached_to_name")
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
	# Frappe's normal File controller still evaluates legacy files. For
	# scoped files the OneChat denial applies even to the uploader.
	return result is not False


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
		f"({f}.attached_to_doctype is null or {f}.attached_to_doctype not in ('OneChat Message','OneChat Note','OneChat Contact','OneChat Conversation')"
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
			"share_doctype": ["in", [store.ISSUE, store.CONTACT, store.MESSAGE, "OneChat Note", "File"]]
		},
		fields=["share_doctype", "share_name"],
		limit_page_length=0,
	)
	files = frappe.get_all(
		"File",
		filters={"attached_to_doctype": ["in", [store.ISSUE, store.CONTACT, store.MESSAGE, "OneChat Note"]]},
		fields=["name", "attached_to_doctype", "attached_to_name", "is_private"],
		limit_page_length=0,
	)
	return {
		"scoped_shares": sum(scoped_reference(x.share_doctype, x.share_name) for x in shares),
		"scoped_public_files": sum(
			not x.is_private and scoped_reference(x.attached_to_doctype, x.attached_to_name) for x in files
		),
	}
