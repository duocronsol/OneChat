import frappe
from frappe import _
from frappe.utils.file_manager import save_file

from onechat.workspace.session import require, require_app_user


@frappe.whitelist()
def upload_whatsapp_attachment():
	require_app_user()
	require("OneChat Message", "create")
	files = getattr(frappe.request, "files", None)
	if not files or "file" not in files:
		frappe.throw(_("No file provided."))

	file_obj = files["file"]
	content = file_obj.stream.read()
	if not content:
		frappe.throw(_("Empty file cannot be uploaded."))

	doctype = frappe.form_dict.get("doctype")
	docname = frappe.form_dict.get("docname")
	if bool(doctype) != bool(docname):
		frappe.throw(_("Choose a valid attachment record."), frappe.PermissionError)

	if doctype:
		from onechat.inbox import issue_security as security
		from onechat.inbox import issue_store as store
		from onechat.workspace.session import require as require_permission

		user = frappe.session.user
		if doctype == store.ISSUE:
			issue = store.read(docname, user)
			store.lock_contact(issue.contact, issue.whatsapp_account)
			issue = store.read(docname, user, lock=True)
			if issue.assigned_to != user or issue.issue_access_state != "Verified" or issue.status == "Resolved":
				store.deny()
		elif doctype == store.MESSAGE:
			row = frappe.db.get_value(
				store.MESSAGE,
				docname,
				["issue_conversation", "issue_route_state", "whatsapp_contact", "whatsapp_account"],
				as_dict=True,
			)
			if not row:
				store.deny()
			decision = security.message_scope(row, user, "read")
			if decision is False:
				store.deny()
			if decision is None:
				security.require_legacy_contact(row.whatsapp_contact)
				from onechat.inbox.conversations import check_visible

				check_visible(row.whatsapp_contact)
		elif doctype == "OneChat Note":
			row = frappe.db.get_value(
				doctype,
				docname,
				["issue_conversation", "reference_doctype", "reference_docname"],
				as_dict=True,
			)
			if not row:
				store.deny()
			decision = security.note_scope(row, user, "read")
			if decision is False:
				store.deny()
			if decision is None:
				if row.reference_doctype == store.CONTACT:
					security.require_legacy_contact(row.reference_docname)
					from onechat.inbox.conversations import check_visible

					check_visible(row.reference_docname)
				else:
					require_permission(doctype, "read")
		elif doctype == store.CONTACT:
			security.require_legacy_contact(docname)
			from onechat.inbox.conversations import check_visible

			check_visible(docname)
		else:
			frappe.throw(_("Attachments can only be linked to OneChat records."), frappe.PermissionError)

	# OneChat conversation attachments are always private. Never trust a
	# client-supplied is_private flag for files that may contain customer data.
	saved = save_file(
		file_obj.filename,
		content,
		doctype or None,
		docname or None,
		is_private=True,
	)
	return {
		"file_url": saved.file_url,
		"file_name": saved.file_name,
		"file_size": saved.file_size,
		"file_id": saved.name,
		"mime_type": saved.file_type,
	}



@frappe.whitelist()
def send_whatsapp_template(reference_doctype: str, reference_name: str, template: str, to: str | int):
	require_app_user()
	require("OneChat Message", "create")
	return send_template_message(reference_doctype, reference_name, template, to)


def send_template_message(reference_doctype, reference_name, template, to):
	doc = frappe.new_doc("OneChat Message")
	doc.update(
		{
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
			"message_type": "Template",
			"message": "Template message",
			"content_type": "text",
			"use_template": True,
			"template": template,
			"to": to,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


@frappe.whitelist()
def react_on_whatsapp_message(emoji: str, reply_to_name: str):
	require_app_user()
	require("OneChat Message", "create")
	reply_to_doc = frappe.get_doc("OneChat Message", reply_to_name)
	to = (reply_to_doc.type == "Incoming" and reply_to_doc.get("from")) or reply_to_doc.to
	doc = frappe.new_doc("OneChat Message")
	doc.update(
		{
			"reference_doctype": reply_to_doc.reference_doctype,
			"reference_name": reply_to_doc.reference_name,
			"message": emoji,
			"to": to,
			"reply_to_message_id": reply_to_doc.message_id,
			"content_type": "reaction",
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name
