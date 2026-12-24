"""Add query prefixes and seed only previously absent singleton policy values."""
import frappe

from onechat.inbox.issue_retention import DEFAULTS, FIELDS, SETTINGS


def execute():
    for names, index in (
        (["issue_access_state", "issue_archived", "status", "resolved_at"], "onechat_issue_archive_due"),
        (["issue_access_state", "issue_archived", "issue_purged_at", "issue_archived_at"], "onechat_issue_archive_page"),
    ):
        frappe.db.add_index("OneChat Conversation", names, index_name=index)
    existing = {row[0] for row in frappe.db.sql("select field from `tabSingles` where doctype=%s", SETTINGS)}
    for field, default in zip(FIELDS, DEFAULTS):
        if field not in existing:
            frappe.db.set_single_value(SETTINGS, field, default)
