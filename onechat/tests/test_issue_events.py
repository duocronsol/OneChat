"""Issue refresh must follow read scope, not notification ownership."""
from unittest.mock import patch

import frappe

from onechat.inbox import issue_events, issue_store as store
from onechat.workspace import session
from onechat.tests.compat import UnitTestCase


class TestIssueEvents(UnitTestCase):
    def test_owner_and_authorized_supervisor_only(self):
        row = frappe._dict(name="ISSUE-1", assigned_to="owner", issue_access_state="Verified")
        users = ["supervisor", "blocked", "disabled", "no_message_read", "owner", "supervisor"]
        with (
            patch.object(frappe.db, "get_value", return_value=row),
            patch.object(frappe, "get_all", return_value=users),
            patch.object(store, "allowed", side_effect=lambda r, u: u in {"owner", "supervisor", "no_message_read"}),
            patch.object(session, "can_read", side_effect=lambda dt, user: not (user == "no_message_read" and dt == store.MESSAGE)),
            patch.object(frappe, "publish_realtime") as publish,
        ):
            issue_events.publish(row.name)
        self.assertEqual({c.kwargs["user"] for c in publish.call_args_list}, {"owner", "supervisor"})
        self.assertEqual(publish.call_count, 2)
        for c in publish.call_args_list:
            self.assertEqual(c.args, ("onechat_issue_message", {"issue": row.name}))
            self.assertEqual(c.kwargs["room"], "user:" + c.kwargs["user"])
            self.assertTrue(c.kwargs["after_commit"])

    def test_unassigned_verified_issue_reaches_only_readable_supervisor(self):
        row = frappe._dict(name="ISSUE-1", assigned_to=None, issue_access_state="Verified")
        with (
            patch.object(frappe.db, "get_value", return_value=row),
            patch.object(frappe, "get_all", return_value=["supervisor"]),
            patch.object(store, "allowed", side_effect=lambda r, u: u == "supervisor"),
            patch.object(session, "can_read", return_value=True),
            patch.object(frappe, "publish_realtime") as publish,
        ):
            issue_events.publish(row.name)
        publish.assert_called_once_with("onechat_issue_message", {"issue": row.name},
            user="supervisor", room="user:supervisor", after_commit=True)

    def test_unverified_issue_never_publishes(self):
        row = frappe._dict(name="ISSUE-1", assigned_to="owner", issue_access_state="Review")
        with (
            patch.object(frappe.db, "get_value", return_value=row),
            patch.object(frappe, "get_all") as users,
            patch.object(frappe, "publish_realtime") as publish,
        ):
            issue_events.publish(row.name)
        users.assert_not_called()
        publish.assert_not_called()
