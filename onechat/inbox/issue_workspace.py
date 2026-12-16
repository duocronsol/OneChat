"""Read-only conversation workspace API.

No creation, reassignment, send or migration RPC until provider, legacy
access and shared-file cutover are qualified. The endpoints recheck issue
ownership on every request and never use a contact-wide history projection.
"""

import frappe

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
def list_issues(status: str = "Open", start: str | int = 0, limit: str | int = 30):
	user = guard()
	session.require_read(store.MESSAGE)
	if status not in ("Open", "Pending", "Resolved"):
		store.deny()
	try:
		start = max(0, min(5000, int(start)))
		limit = min(100, max(1, int(limit)))
	except (TypeError, ValueError):
		store.deny()
	return {"rows": store.list_issues(user, limit, start, status, verified_only=True)}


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
