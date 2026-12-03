"""Add a covering lookup prefix for account-scoped reply checks.

Runs after model sync and is safe to re-run. Frappe owns DDL and commit
handling; never call from request handling.
"""
import frappe

DOCTYPE = "OneChat Message"
INDEX = "onechat_contact_account_type_creation"
FIELDS = ["whatsapp_contact", "whatsapp_account", "type", "creation"]


def execute():
    if not frappe.db.table_exists(DOCTYPE):
        return False
    if not all(frappe.db.has_column(DOCTYPE, name) for name in FIELDS):
        return False
    frappe.db.add_index(DOCTYPE, FIELDS, index_name=INDEX)
    return True
