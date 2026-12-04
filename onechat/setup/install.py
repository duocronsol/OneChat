import frappe


def before_install():
	roles_to_create = ["OneChat Agent", "OneChat Manager", "OneChat Admin"]

	for role_name in roles_to_create:
		if not frappe.db.exists("Role", role_name):
			role = frappe.get_doc({"doctype": "Role", "role_name": role_name})
			role.insert(ignore_permissions=True)
			frappe.db.commit()  # nosemgrep: frappe-manual-commit - persist roles during bench app install


def before_uninstall():
	"""Let Frappe remove app-owned modules and DocTypes in dependency order.

	Role records are intentionally retained. They may still be referenced
	by custom permissions, workflows or integrations outside the app.
	This hook must not delete anything: Frappe also calls it on dry-run.
	"""
	return None
