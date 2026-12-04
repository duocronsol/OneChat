"""Rollback-only checks of external search and delayed alert permissions."""
import secrets
import sys
from unittest.mock import patch

import frappe
from onechat.inbox import conversations as inbox, followups, visibility as v
from frappe.utils import now_datetime
from onechat.workspace import notifications, session
from onechat.collaboration import threads as t


def run():
    assert frappe.session.user == "Administrator"
    tag = "B111-search-" + secrets.token_hex(8)
    users = [u for u in v.app_users() if t.registered(u) and not session.is_admin(u)]
    assert len(users) >= 2, "Two ordinary registered agents required"
    a, b = users[:2]
    tables = (v.CONTACT, "OneChat Message", "OneChat Team", v.MEMBER, "Notification Log", "OneChat Contact Account")
    counts = {dt: frappe.db.count(dt) for dt in tables}

    def insert(dt, suffix, **fields):
        name = tag + suffix
        doc = frappe.get_doc({"doctype": dt, **fields})
        doc.name = name
        doc.db_insert()
        return name

    try:
        team = insert("OneChat Team", "-team", team_name=tag)
        insert(v.MEMBER, "-member", user=a, parent=team, parenttype="OneChat Team",
               parentfield="members", idx=1)
        contact = insert(v.CONTACT, "-contact", contact_name=tag, assigned_to=a,
                         team=team, channel="WhatsApp", disable=0)
        allowed = insert("OneChat Message", "-allowed", whatsapp_contact=contact,
                         content_type="text", message=tag)
        blocked_account = tag + "-blocked"
        blocked = insert("OneChat Message", "-blocked-msg", whatsapp_contact=contact,
                         whatsapp_account=blocked_account, content_type="text", message=tag)
        frappe.set_user(a)
        frappe.local.onechat_visibility_mode = v.TEAM
        frappe.local.onechat_account_teams = {blocked_account: {"unrelated-synthetic-team"}}
        assert v.recipient(contact, a)
        assert not v.recipient(contact, b)
        assert {r["name"] for r in inbox.search_thread(contact, tag)} == {allowed}
        assert blocked not in {r.name for r in inbox.messages(contact)["messages"]}
        print("external_search_and_history_account_scope PASS")
        stamp = now_datetime()
        frappe.db.set_value(v.CONTACT, contact, {"last_message": tag, "last_message_at": stamp, "unread_count": 3})
        insert("OneChat Contact Account", "-hidden-history", parent=contact, parenttype=v.CONTACT,
               parentfield="accounts", idx=1, account=blocked_account,
               last_message=tag, last_message_at=stamp, unread_count=3)
        row = next(r for r in inbox.conversations(search=tag) if r.name == contact)
        assert not row.last_message and not row.last_visible_chat_at and not row.unread_count
        assert inbox.count_where({"name": contact, "unread_count": [">", 0]}) == 0
        assert not any(r.name == contact for r in inbox.conversations(search=tag, activity="chats"))
        insert("OneChat Contact Account", "-visible-history", parent=contact, parenttype=v.CONTACT,
               parentfield="accounts", idx=2, account=tag + "-visible",
               last_message="visible synthetic preview", last_message_at=stamp, unread_count=1)
        row = next(r for r in inbox.conversations(search=tag) if r.name == contact)
        assert row.last_message == "visible synthetic preview" and row.unread_count == 1
        assert inbox.count_where({"name": contact, "unread_count": [">", 0]}) == 1
        print("hidden_aggregate_preview_timestamp_and_unread_scope PASS")
        with patch.object(frappe, "publish_realtime") as emit:
            followups.alert(b, contact, "followup", tag)
            emit.assert_not_called()
            assert frappe.db.count("Notification Log") == counts["Notification Log"]
            followups.alert(a, contact, "followup", tag)
            assert emit.call_args.kwargs["user"] == a
            print("delayed_reminder_recipient_scope PASS")
        frappe.db.set_value(v.CONTACT, contact, {"assigned_to": None})
        assert v.recipient(contact, a) and not v.recipient(contact, b)
        with patch.object(notifications, "stored", return_value={}), patch.object(notifications, "notify") as notify, patch.object(frappe, "publish_realtime") as emit:
            told = notifications.payment_alert(tag, contact, "100", tag, [a, b])
            assert told == [a]
            assert notify.call_args.args[0] == a
            assert emit.call_args.kwargs["user"] == a
            print("payment_alert_recipient_scope PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.cache().delete_value(notifications.PAYMENT_ALERT.format(tag))
        frappe.db.rollback()
    assert all(frappe.db.count(dt) == n for dt, n in counts.items())
    print("synthetic_fixtures_rolled_back PASS")


if __name__ == "__main__":
    frappe.init(site=sys.argv[1], sites_path=sys.argv[2])
    frappe.connect()
    frappe.set_user("Administrator")
    try:
        run()
    finally:
        frappe.db.rollback()
        frappe.destroy()
