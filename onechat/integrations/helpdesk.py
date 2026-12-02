"""Local Frappe Helpdesk integration, using explicit ERPNext customer links."""

import frappe
from frappe import _
from frappe.utils import cint

from onechat import integrations
from onechat.inbox.conversations import guard
from onechat.inbox.visibility import check
from onechat.integrations import connection, links
from onechat.workspace.session import can_read, require_app_user

PAGE_SIZE = 20


def ready():
	return "helpdesk" in frappe.get_installed_apps() and all(
		frappe.db.exists("DocType", name) for name in ("HD Ticket", "HD Customer")
	)


def spec():
	return {
		"name": "helpdesk",
		"label": _("Frappe Helpdesk"),
		"app": "helpdesk",
		"ready": "onechat.integrations.helpdesk.ready",
		"icon": "lucide-headset",
		"category": _("Support"),
		"docs_url": "https://docs.frappe.io/helpdesk",
		"description": _("See a linked customer's support tickets beside the conversation."),
		"features": [
			_("Use the existing ERPNext customer relationship"),
			_("Browse recent and older tickets, with status and priority"),
			_("Respect Helpdesk document permissions"),
		],
		"sites_help": _("Connects to Helpdesk on this site using each agent's permissions."),
	}


def customer_ids(contact):
	"""Resolve local ERPNext customers to HD Customers, never by similar names."""
	if "erpnext" not in frappe.get_installed_apps() or connection.site("erpnext").is_remote():
		return []
	if not can_read("Customer") or not can_read("HD Customer"):
		return []

	erp_names = sorted({
		row.name for row in links.of(contact)
		if row.doctype == "Customer" and can_read("Customer", row.name)
	})
	if not erp_names or not frappe.get_meta("HD Customer").has_field("erpnext_customer"):
		return []

	return frappe.get_list(
		"HD Customer",
		filters={"erpnext_customer": ["in", erp_names]},
		pluck="name",
		limit_page_length=0,
	)


@frappe.whitelist()
def tickets(contact: str, start: int = 0, status: str = '', include_links: int = 0):
	require_app_user()
	guard()
	check(contact)
	if not integrations.find("helpdesk"):
		frappe.throw(_("Helpdesk integration is not connected."), frappe.PermissionError)
	if not can_read("HD Ticket"):
		return {"rows": [], "has_more": False, "reason": "permission"}

	customers = customer_ids(contact)
	if not customers:
		return {"rows": [], "has_more": False, "reason": "unlinked"}

	start = max(0, cint(start))
	fields = ["name", "subject", "status", "priority", "customer", "modified"]
	filters = {"customer": ["in", customers]}
	if status:
		filters["status"] = status
	rows = frappe.get_list(
		"HD Ticket",
		filters=filters,
		fields=fields,
		order_by="modified desc, name desc",
		limit_start=start,
		limit_page_length=PAGE_SIZE + 1,
	)
	if cint(include_links):
		from onechat.integrations.ticket_links import pinned
		linked = pinned(contact, [row.name for row in rows[:PAGE_SIZE]])
		for row in rows[:PAGE_SIZE]:
			row["linked"] = row.name in linked
	return {
		"rows": rows[:PAGE_SIZE],
		"has_more": len(rows) > PAGE_SIZE,
		"next_start": start + PAGE_SIZE,
		"reason": "",
	}
