"""Read-only site integration for the unified Inbox projection.
Run from an initialized authorized bench console. No customer sends.
"""
from unittest.mock import patch

import frappe
from onechat.inbox import activity, conversations
from onechat.calling.inbox_activity import timeline
from onechat.workspace.session import can_use_app, can_read


def execute():
    original = frappe.session.user
    users = ["Administrator"] + frappe.get_all("OneChat User",
        filters={"enabled": 1, "user": ["!=", "Administrator"]},
        pluck="user", limit_page_length=3)
    try:
        for user in users:
            frappe.set_user(user)
            frappe.local.onechat_view_filters = None
            if not can_use_app() or not can_read("OneChat Contact"):
                continue
            all_rows = conversations.conversations(limit=100)
            calls = conversations.conversations(activity="calls", limit=100)
            active = conversations.conversations(activity="active", limit=100)
            chats = conversations.conversations(activity="chats", limit=100)
            assert all(r.last_call_at for r in calls)
            assert all(r.active_call_count > 0 for r in active)
            assert all(r.last_visible_chat_at for r in chats)
            assert {r.name for r in active} <= {r.name for r in calls} <= {r.name for r in all_rows}
            assert all(str(a.last_activity_at or "") >= str(b.last_activity_at or "")
                for a,b in zip(all_rows, all_rows[1:]))
            for row in calls:
                assert timeline(row.name)["rows"]
            assert [r.name for r in conversations.conversations(limit=2)] == [r.name for r in all_rows[:2]]
            print("permission_scope_verified",len(all_rows),len(calls),len(active),len(chats))
        frappe.set_user("Administrator")
        call_accounts = frappe.get_all(activity.CALL, pluck="account", distinct=True)
        with patch.object(activity.numbers, "hidden", return_value=call_accounts):
            assert not conversations.conversations(activity="calls", limit=100)
        print("hidden_account_projection_excluded",True)
    finally:
        frappe.set_user(original)
        frappe.local.onechat_view_filters = None
