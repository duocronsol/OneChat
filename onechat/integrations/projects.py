"""Local ERPNext project/task context for authorized OneChat agents.

This is not a guest or WhatsApp automation endpoint. A project identifier
is never treated as evidence that a caller is authorized to see a project.
"""
from html import escape

import frappe
from frappe import _
from frappe.utils import cint
from onechat import integrations
from onechat.integrations import connection, links
from onechat.inbox.conversations import guard
from onechat.inbox.visibility import check
from onechat.workspace.session import require_app_user, can, can_read

PAGE = 20


def ready():
	return bool(integrations.find("erpnext") and "erpnext" in frappe.get_installed_apps()
		and not connection.site("erpnext").is_remote())


def customers(contact):
	if not ready() or not can_read("Customer"):
		return []
	return sorted({row.name for row in links.of(contact)
		if row.doctype == "Customer" and can_read("Customer", row.name)})


def scoped_project(contact, name):
	project = frappe.get_doc("Project", name)
	project.check_permission("read")
	if not project.customer or project.customer not in customers(contact):
		frappe.throw(_("Project is not linked to this conversation's customer."), frappe.PermissionError)
	return project


def scoped_task(contact, name, write=False):
	task = frappe.get_doc("Task", name)
	task.check_permission("read")
	if not task.project:
		frappe.throw(_("Task has no linked project."), frappe.PermissionError)
	scoped_project(contact, task.project)
	if write:
		task.check_permission("write")
	return task


def project_status(contact, data):
	project = scoped_project(contact, data["project"])
	return {"reference": project.name, "subject": project.project_name, "status": project.status}


def task_status(contact, data):
	task = scoped_task(contact, data["task"])
	return {"reference": task.name, "subject": task.subject, "status": task.status, "priority": task.priority}


def create_task(contact, data):
	project = scoped_project(contact, data["project"])
	task = frappe.get_doc({"doctype": "Task", "project": project.name, "subject": data["subject"],
		"description": escape(data["description"]).replace("\n", "<br>")})
	task.insert()
	return {"reference": task.name, "subject": task.subject, "status": task.status}


def update_task(contact, data):
	task = scoped_task(contact, data["task"], write=True)
	field = frappe.get_meta("Task").get_field("status")
	if not field or field.fieldtype != "Select" or data["status"] not in (field.options or "").splitlines():
		frappe.throw(_("Select a valid task status."))
	task.status = data["status"]
	task.save()
	task.reload()
	if task.status != data["status"]:
		frappe.throw(_("ERPNext did not permit this status."))
	return {"reference": task.name, "status": task.status}


def access(contact):
	require_app_user()
	guard()
	check(contact)


def page(doctype, filters, fields, start):
	start = min(5000, max(0, cint(start)))
	rows = frappe.get_list(doctype, filters=filters, fields=fields,
		order_by="modified desc, name desc", limit_start=start, limit_page_length=PAGE + 1)
	return {"rows": rows[:PAGE], "has_more": len(rows) > PAGE, "next_start": start + PAGE}


@frappe.whitelist()
def projects(contact: str, start: int = 0):
	access(contact)
	names = customers(contact)
	if not names or not can_read("Project"):
		return {"rows": [], "has_more": False, "reason": "unlinked"}
	return page("Project", {"customer": ["in", names]},
		["name", "project_name", "status", "customer", "percent_complete"], start)


@frappe.whitelist()
def tasks(contact: str, project: str, start: int = 0):
	access(contact)
	scoped_project(contact, project)
	if not can_read("Task"):
		return {"rows": [], "has_more": False, "reason": "permission"}
	return page("Task", {"project": project}, ["name", "subject", "status", "priority"], start)
