"""Retention boundaries: no active/ambiguous/foreign issue can be archived or purged."""

from unittest.mock import Mock, patch

import frappe
from frappe.utils import add_days, now_datetime

from onechat.inbox import issue_retention as retention
from onechat.inbox import issue_store as store
from onechat.tests.compat import UnitTestCase


class TestIssueRetention(UnitTestCase):
	def row(self, **updates):
		value = frappe._dict(
			name="ISSUE",
			contact="CONTACT",
			whatsapp_account="ACCOUNT",
			issue_access_state="Verified",
			assigned_to="OWNER",
			status="Resolved",
			issue_archived=0,
			issue_retention_hold=0,
			issue_purged_at=None,
			resolved_at=add_days(now_datetime(), -20),
		)
		value.update(updates)
		return value

	def test_only_verified_resolved_and_not_purged(self):
		self.assertTrue(retention.eligible(self.row()))
		for updates in (
			{"status": "Open"},
			{"status": "Pending"},
			{"issue_access_state": "Review"},
			{"issue_purged_at": now_datetime()},
		):
			self.assertFalse(retention.eligible(self.row(**updates)))

	def test_owner_only_and_manual_setting(self):
		with (
			patch.object(retention.session, "is_onechat_admin", return_value=False),
			patch.object(retention, "policy", return_value={"issue_manual_archive": 1}),
		):
			self.assertTrue(retention.may_archive(self.row(), "OWNER"))
			self.assertFalse(retention.may_archive(self.row(), "OTHER"))
			self.assertFalse(retention.may_archive(self.row(status="Pending"), "OWNER"))
		with (
			patch.object(retention.session, "is_onechat_admin", return_value=False),
			patch.object(retention, "policy", return_value={"issue_manual_archive": 0}),
		):
			self.assertFalse(retention.may_archive(self.row(), "OWNER"))
			self.assertTrue(retention.may_archive(self.row(issue_archived=1), "OWNER"))

	def test_archive_and_restore_keep_status(self):
		with (
			patch("onechat.inbox.issue_activity.change_locked") as write,
			patch("onechat.inbox.issue_events.publish"),
		):
			retention.change_archive(self.row(), True, "OWNER")
			values = write.call_args.args[1]
			self.assertEqual(values["issue_archived"], 1)
			self.assertEqual(values["issue_unread_count"], 0)
			self.assertNotIn("status", values)
			retention.change_archive(self.row(issue_archived=1), False, "OWNER")
			values = write.call_args.args[1]
			self.assertEqual(values["issue_archived"], 0)
			self.assertIsNotNone(values["issue_restored_at"])
			self.assertNotIn("status", values)

	def test_policy_defaults_and_purge_off(self):
		with patch.object(frappe, "get_cached_doc", return_value=frappe._dict()):
			self.assertEqual(
				retention.policy(), dict(zip(retention.FIELDS, retention.DEFAULTS, strict=False))
			)
		self.assertEqual(retention.DEFAULTS[3], 0)

	def test_retention_setting_changes_require_exact_admin(self):
		doc = Mock()
		doc.has_value_changed.return_value = True
		with (
			patch.object(retention.session, "is_onechat_admin", return_value=False),
			patch.object(store, "deny", side_effect=frappe.PermissionError),
		):
			with self.assertRaises(frappe.PermissionError):
				retention.validate_settings(doc)

	def test_scheduler_candidates_are_resolved_only(self):
		with patch.object(frappe, "get_all", return_value=[]) as get_all:
			retention.candidates(False, now_datetime())
			filters = get_all.call_args.kwargs["filters"]
			self.assertEqual(filters["status"], "Resolved")
			self.assertEqual(filters["issue_access_state"], "Verified")
			self.assertEqual(filters["issue_archived"], 0)
			retention.candidates(True, now_datetime(), purge=True)
			filters = get_all.call_args.kwargs["filters"]
			self.assertEqual(filters["issue_archived"], 1)
			self.assertEqual(filters["issue_retention_hold"], 0)
			self.assertIn("issue_archived_at", filters)

	def test_purge_refuses_held_open_and_recent(self):
		for updates in (
			{"issue_retention_hold": 1},
			{"status": "Open"},
			{"issue_archived_at": now_datetime()},
			{"issue_purged_at": now_datetime()},
		):
			row = self.row(
				issue_archived=1, issue_archived_at=add_days(now_datetime(), -400), csat_delivery_state="Sent"
			)
			row.update(updates)
			with (
				patch.object(frappe.db, "get_value", side_effect=[row, row]),
				patch.object(store, "lock_contact"),
				patch.object(frappe.db, "set_value") as write,
			):
				retention.purge_issue("ISSUE", add_days(now_datetime(), -365))
				write.assert_not_called()

	def test_archive_search_parameterizes_content_and_account_scope(self):
		with (
			patch.object(store, "enabled_agent", return_value=True),
			patch.object(retention.session, "is_admin", return_value=False),
			patch("onechat.workspace.numbers.hidden", return_value=["HIDDEN"]),
			patch("onechat.inbox.accounts.blocked", return_value={"BLOCKED"}),
			patch.object(frappe.db, "sql", return_value=[]) as sql,
		):
			self.assertEqual(retention.archive_list("OWNER", 5001, 25, "quote' test", "all", None), [])
		query, params = sql.call_args.args[:2]
		self.assertNotIn("quote' test", query)
		self.assertIn("%quote' test%", params.values())
		self.assertIn("OWNER", params.values())
		self.assertIn("HIDDEN", params.values())
		self.assertIn("BLOCKED", params.values())
		self.assertIn("issue_conversation", query)
