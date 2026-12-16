"""Only OneChat Admin may enable or disable the Issue Inbox."""

import unittest
from unittest.mock import Mock, patch

import frappe
from onechat.automation import run_as
from onechat.onechat.doctype.onechat_settings.onechat_settings import OneChatSettings
from onechat.workspace.session import is_onechat_admin, issue_inbox_enabled


def raise_permission(message, exception=None):
    raise (exception or Exception)(message)


class TestOneChatSettingsAdminOnly(unittest.TestCase):
    def _validate(self, user, roles, changed=True):
        doc = Mock()
        doc.has_value_changed.return_value = changed
        doc.get.return_value = None
        doc.validate_retention = Mock()
        with (
            patch.object(frappe, "session", frappe._dict(user=user)),
            patch.object(frappe, "get_roles", return_value=roles),
            patch.object(run_as, "check_user"),
            patch.object(frappe, "throw", side_effect=raise_permission),
        ):
            OneChatSettings.validate(doc)
        return doc

    def test_onechat_admin_can_toggle(self):
        doc = self._validate("admin@example.com", ["OneChat Admin", "OneChat Agent"])
        doc.validate_retention.assert_called_once_with()

    def test_administrator_can_toggle(self):
        doc = self._validate("Administrator", ["System Manager"])
        doc.validate_retention.assert_called_once_with()

    def test_system_manager_cannot_toggle(self):
        with self.assertRaises(frappe.PermissionError):
            self._validate("sys@example.com", ["System Manager"])

    def test_onechat_manager_cannot_toggle(self):
        with self.assertRaises(frappe.PermissionError):
            self._validate("manager@example.com", ["OneChat Manager"])

    def test_agent_cannot_toggle(self):
        with self.assertRaises(frappe.PermissionError):
            self._validate("agent@example.com", ["OneChat Agent"])

    def test_manager_can_save_other_settings_without_changing_issue_flag(self):
        doc = self._validate("manager@example.com", ["OneChat Manager"], changed=False)
        doc.validate_retention.assert_called_once_with()

    def test_onechat_admin_session_flag_is_role_specific(self):
        with (
            patch.object(frappe, "session", frappe._dict(user="admin@example.com")),
            patch.object(frappe, "get_roles", return_value=["OneChat Admin"]),
        ):
            self.assertTrue(is_onechat_admin())

        with (
            patch.object(frappe, "session", frappe._dict(user="manager@example.com")),
            patch.object(frappe, "get_roles", return_value=["OneChat Manager"]),
        ):
            self.assertFalse(is_onechat_admin())

    def test_issue_inbox_session_flag_reads_single_setting(self):
        db = frappe._dict(
            exists=Mock(return_value=True),
            get_single_value=Mock(return_value=1),
        )
        meta = frappe._dict(has_field=Mock(return_value=True))
        with (
            patch.object(frappe, "db", db),
            patch.object(frappe, "get_meta", return_value=meta),
        ):
            self.assertTrue(issue_inbox_enabled())
        db.get_single_value.assert_called_once_with("OneChat Settings", "issue_inbox_enabled")

    def test_issue_inbox_session_flag_defaults_off_without_field(self):
        db = frappe._dict(exists=Mock(return_value=True), get_single_value=Mock(return_value=1))
        meta = frappe._dict(has_field=Mock(return_value=False))
        with (
            patch.object(frappe, "db", db),
            patch.object(frappe, "get_meta", return_value=meta),
        ):
            self.assertFalse(issue_inbox_enabled())
        db.get_single_value.assert_not_called()


if __name__ == "__main__":
    unittest.main()
