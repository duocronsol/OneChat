"""Resolved-only issue retention; never removes ERP records or issue identity."""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_datetime, now_datetime

from onechat.inbox import issue_store as store
from onechat.workspace import session

SETTINGS = "OneChat Settings"
FIELDS = (
	"issue_auto_archive",
	"issue_archive_days",
	"issue_manual_archive",
	"issue_auto_purge",
	"issue_purge_days",
)
DEFAULTS = (1, 7, 1, 0, 365)
BATCH = 100


def policy():
	doc = frappe.get_cached_doc(SETTINGS)
	return {
		key: cint(doc.get(key) if doc.get(key) is not None else default)
		for key, default in zip(FIELDS, DEFAULTS, strict=False)
	}


def validate_settings(doc):
	if any(doc.has_value_changed(key) for key in FIELDS) and not session.is_onechat_admin():
		store.deny()
	for field, low in (("issue_archive_days", 1), ("issue_purge_days", 30)):
		value = doc.get(field)
		if value not in (None, "") and not low <= cint(value) <= 3650:
			frappe.throw(_("Retention days must be between {0} and 3650.").format(low))


def eligible(row):
	return bool(
		row
		and row.status == "Resolved"
		and row.issue_access_state == "Verified"
		and not row.get("issue_purged_at")
	)


def may_archive(row, user):
	return bool(
		eligible(row)
		and (
			session.is_onechat_admin(user)
			or (row.assigned_to == user and (row.get("issue_archived") or policy()["issue_manual_archive"]))
		)
	)


def archive_list(user, start, limit, search, view, label):
	from onechat.inbox import accounts
	from onechat.workspace import numbers

	if view not in ("all", "mine") or not store.enabled_agent(user):
		return []
	issue = frappe.qb.DocType(store.ISSUE)
	contact = frappe.qb.DocType(store.CONTACT)
	message = frappe.qb.DocType(store.MESSAGE)
	tags = frappe.qb.DocType("OneChat Contact Label")
	scope = (
		(issue.issue_access_state == "Verified")
		& (issue.status == "Resolved")
		& (issue.issue_archived == 1)
		& issue.issue_purged_at.isnull()
		& issue.whatsapp_account.isnotnull()
		& (issue.whatsapp_account != "")
	)
	if view == "mine" or not session.is_admin(user):
		scope &= issue.assigned_to == user
	hidden = set(numbers.hidden(user)) | accounts.blocked(user)
	if hidden:
		scope &= issue.whatsapp_account.notin(sorted(hidden))
	if label:
		labelled = (
			frappe.qb.from_(tags)
			.select(tags.parent)
			.where(
				(tags.parenttype == store.ISSUE)
				& (tags.parentfield == "issue_labels")
				& (tags.label == label)
			)
		)
		scope &= issue.name.isin(labelled)
	if search:
		term = "%" + search[:100] + "%"
		contacts = (
			frappe.qb.from_(contact)
			.select(contact.name)
			.where(contact.contact_name.like(term) | contact.mobile_no.like(term))
		)
		matches = (
			frappe.qb.from_(message)
			.select(message.issue_conversation)
			.where(
				(message.issue_route_state == "Linked")
				& (message.whatsapp_contact == issue.contact)
				& (message.whatsapp_account == issue.whatsapp_account)
				& message.message.like(term)
			)
		)
		scope &= (
			issue.name.like(term)
			| issue.subject.like(term)
			| issue.assigned_to.like(term)
			| issue.team.like(term)
			| issue.issue_archived_at.like(term)
			| issue.resolved_at.like(term)
			| issue.contact.isin(contacts)
			| issue.name.isin(matches)
		)
	from pypika import Order

	rows = (
		frappe.qb.from_(issue)
		.select(*(issue[field] for field in store.FIELDS))
		.where(scope)
		.orderby(issue.issue_archived_at, issue.name, order=Order.desc)
		.limit(limit)
		.offset(start)
		.run(as_dict=True)
	)
	return [store.project(row, user) for row in rows if store.allowed(row, user)]


def change_archive(row, archive, actor, *, automatic=False):
	from onechat.inbox import issue_activity, issue_events

	if not eligible(row):
		store.deny()
	if bool(row.get("issue_archived")) == archive:
		return
	issue_activity.change_locked(
		row,
		{
			"issue_archived": int(archive),
			"issue_archived_at": now_datetime() if archive else None,
			"issue_archived_by": actor if archive else None,
			**({"issue_unread_count": 0} if archive else {"issue_restored_at": now_datetime()}),
		},
		actor=actor,
		automation=automatic,
	)
	issue_events.publish(row.name)


@frappe.whitelist(methods=["POST"])
def set_archive(names: list[str] | str, archived: int | str = 1):
	from onechat.inbox.issue_workspace import guard

	user = guard()
	session.require_read(store.MESSAGE)
	if isinstance(names, str):
		try:
			names = json.loads(names)
		except ValueError:
			store.deny()
	if (
		not isinstance(names, list)
		or not 1 <= len(names) <= BATCH
		or any(not isinstance(n, str) or not 0 < len(n) <= 140 for n in names)
	):
		store.deny()
	if str(archived) not in ("0", "1"):
		store.deny()
	# Same exact row and owner under lock; no partial success on invalid bulk selection.
	for name in sorted(set(names)):
		row = store.read(name, user, lock=True)
		if not may_archive(row, user):
			store.deny()
		change_archive(row, bool(cint(archived)), user)
	return {"changed": len(set(names))}


@frappe.whitelist(methods=["POST"])
def set_hold(name: str, hold: int | str = 1):
	from onechat.inbox import issue_activity, issue_events
	from onechat.inbox.issue_workspace import guard

	user = guard()
	if not session.is_onechat_admin(user) or str(hold) not in ("0", "1"):
		store.deny()
	row = store.read(name, user, lock=True)
	if not eligible(row):
		store.deny()
	issue_activity.change_locked(row, {"issue_retention_hold": cint(hold)}, actor=user)
	issue_events.publish(row.name)
	return {"held": bool(cint(hold))}


@frappe.whitelist(methods=["POST"])
def get_policy():
	session.require_app_user()
	if not session.is_onechat_admin():
		store.deny()
	return policy()


@frappe.whitelist(methods=["POST"])
def save_policy(values: dict | str):
	session.require_app_user()
	if not session.is_onechat_admin():
		store.deny()
	if isinstance(values, str):
		try:
			values = json.loads(values)
		except ValueError:
			store.deny()
	if not isinstance(values, dict) or set(values) != set(FIELDS):
		store.deny()
	if any(
		str(values[key]) not in ("0", "1")
		for key in ("issue_auto_archive", "issue_manual_archive", "issue_auto_purge")
	):
		store.deny()
	doc = frappe.get_single(SETTINGS)
	doc.update({key: cint(value) for key, value in values.items()})
	doc.save()
	return policy()


def candidates(archived, before, *, purge=False):
	filters = {
		"status": "Resolved",
		"issue_access_state": "Verified",
		"issue_archived": int(archived),
		"issue_purged_at": ["is", "not set"],
		"issue_archived_at" if archived else "resolved_at": ["<=", before],
	}
	if purge:
		filters["issue_retention_hold"] = 0
		filters["csat_delivery_state"] = ["not in", ["Queued", "Sending", "Uncertain"]]
	return frappe.get_all(
		store.ISSUE,
		filters=filters,
		or_filters=None
		if archived
		else [["issue_restored_at", "is", "not set"], ["issue_restored_at", "<=", before]],
		pluck="name",
		order_by=("issue_archived_at" if archived else "resolved_at") + " asc,name asc",
		limit_page_length=BATCH,
	)


def due(row, field, before):
	return bool(row.get(field) and get_datetime(row.get(field)) <= get_datetime(before))


def run():
	from onechat.inbox import issue_security

	if not issue_security.ready() or not frappe.db.has_column(store.ISSUE, "issue_archived"):
		return
	rules = policy()
	if rules["issue_auto_archive"]:
		before = add_days(now_datetime(), -max(1, rules["issue_archive_days"]))
		for name in candidates(False, before):
			try:
				row = frappe.db.get_value(store.ISSUE, name, store.FIELDS, as_dict=True, for_update=True)
				if (
					eligible(row)
					and not row.issue_archived
					and due(row, "resolved_at", before)
					and (not row.get("issue_restored_at") or due(row, "issue_restored_at", before))
				):
					change_archive(row, True, "Administrator", automatic=True)
				frappe.db.commit()  # bounded system job, release issue locks
			except Exception:
				frappe.db.rollback()
				frappe.log_error(title="OneChat issue archival failed")
	if rules["issue_auto_purge"]:
		before = add_days(now_datetime(), -max(30, rules["issue_purge_days"]))
		for name in candidates(True, before, purge=True):
			try:
				current = policy()
				if not current["issue_auto_purge"]:
					break
				purge_issue(name, add_days(now_datetime(), -max(30, current["issue_purge_days"])))
				frappe.db.commit()  # bounded system job, release issue locks
			except Exception:
				frappe.db.rollback()
				frappe.log_error(title="OneChat issue purge failed")


def purge_issue(name, before, *, actor="Administrator", manual=False):
	"""Redact issue-owned bodies, keeping stable routing IDs and analytics.

	Provider IDs remain as deduplication tombstones; files shared with any
	other record are never deleted. No contact/ERP document is deleted.
	"""
	from onechat.inbox import issue_activity, issue_events

	identity = frappe.db.get_value(store.ISSUE, name, ["contact", "whatsapp_account"], as_dict=True)
	if not identity:
		return
	# Follow the contact -> issue lock ordering used by inbound survey/routing.
	store.lock_contact(identity.contact, identity.whatsapp_account)
	row = frappe.db.get_value(
		store.ISSUE, name, [*store.FIELDS, "csat_delivery_state"], as_dict=True, for_update=True
	)
	if not (
		eligible(row)
		and (not manual or store.allowed(row, actor))
		and row.issue_archived
		and not row.issue_retention_hold
		and due(row, "issue_archived_at", before)
		and row.csat_delivery_state not in ("Queued", "Sending", "Uncertain")
	):
		return
	scope = {
		"issue_conversation": name,
		"issue_route_state": "Linked",
		"whatsapp_contact": row.contact,
		"whatsapp_account": row.whatsapp_account,
	}
	# Redact rather than delete the provider identity rows: late webhooks/replies
	# must not resurrect history or break links to business data.
	messages = frappe.get_all(store.MESSAGE, filters=scope, fields=["name", "attach"], limit_page_length=0)
	for message in messages:
		frappe.db.set_value(
			store.MESSAGE,
			message.name,
			{
				**{
					key: None
					for key in (
						"message",
						"attach",
						"link_url",
						"media_id",
						"template_parameters",
						"template_header_parameters",
						"body_param",
						"buttons",
						"products",
						"flow_response",
						"flow_token",
						"referral",
						"error_message",
					)
				},
				"latitude": 0,
				"longitude": 0,
			},
			update_modified=False,
		)
	for note in frappe.get_all(
		"OneChat Note",
		filters={
			"issue_conversation": name,
			"reference_doctype": store.CONTACT,
			"reference_docname": row.contact,
		},
		pluck="name",
		limit_page_length=0,
	):
		frappe.db.set_value(
			"OneChat Note",
			note,
			{"title": "Purged", "content": "Purged", "mentions": None},
			update_modified=False,
		)
	for reminder in frappe.get_all(
		"OneChat Reminder",
		filters={"issue_conversation": name, "contact": row.contact},
		pluck="name",
		limit_page_length=0,
	):
		frappe.db.set_value("OneChat Reminder", reminder, {"note": None}, update_modified=False)
	# Retain historical metrics and ID; delete exclusive attachment records only.
	from onechat.workspace.retention import protected_files

	protected = protected_files()
	for message in messages:
		url = message.attach
		if (
			not url
			or not url.startswith("/private/files/")
			or url in protected
			or frappe.db.exists(store.MESSAGE, {"attach": url})
		):
			continue
		files = frappe.get_all(
			"File",
			filters={"file_url": url},
			fields=["name", "attached_to_doctype", "attached_to_name"],
			limit_page_length=0,
		)
		if (
			len(files) == 1
			and files[0].attached_to_doctype == store.MESSAGE
			and files[0].attached_to_name == message.name
		):
			# Standard Frappe deletion retains filesystem copies shared by hash.
			frappe.delete_doc("File", files[0].name, ignore_permissions=True)
	# Existing Version activity can contain earlier subject text. Preserve audit
	# event identities/actors/timestamps, but remove the previous values.
	for version in frappe.get_all(
		"Version",
		filters={"ref_doctype": store.ISSUE, "docname": name},
		fields=["name", "data"],
		limit_page_length=0,
	):
		try:
			payload = json.loads(version.data or "{}")
		except (ValueError, TypeError):
			continue
		event = payload.get("onechat_issue_activity")
		if isinstance(event, dict) and event.get("action") == "subject":
			event.update(old=None, new=None)
			frappe.db.set_value(
				"Version", version.name, "data", frappe.as_json(payload), update_modified=False
			)
	# Never copy the old subject into the purge audit record.
	frappe.db.set_value(
		store.ISSUE,
		name,
		{
			"subject": "Purged conversation",
			"resolution_note": None,
			"csat_token_hash": None,
			"issue_unread_count": 0,
		},
		update_modified=False,
	)
	issue_activity.change_locked(row, {"issue_purged_at": now_datetime()}, actor=actor, automation=not manual)
	issue_events.publish(name)
	return True


@frappe.whitelist(methods=["POST"])
def purge_now(name: str, confirm: str):
	"""Manual admin purge still honors the configured minimum retention period."""
	from onechat.inbox.issue_workspace import guard

	actor = guard()
	session.require_read(store.MESSAGE)
	if not session.is_onechat_admin(actor) or confirm != "PURGE":
		store.deny()
	store.read(name, actor)
	before = add_days(now_datetime(), -max(30, policy()["issue_purge_days"]))
	if not purge_issue(name, before, actor=actor, manual=True):
		frappe.throw(_("This conversation is protected, too recent, or not eligible for purging."))
	return {"purged": True}
