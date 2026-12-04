"""B111 rollback-only acceptance on a schema-compatible site; no provider traffic."""
import base64
import json
from pathlib import Path
import secrets
import sys
from unittest.mock import patch

import frappe
from onechat.inbox import visibility as v, conversations as inbox
from onechat.workspace import session
from onechat.collaboration import api, governance, media, alerts, search, threads as t
from onechat.workspace import push_policy, push_outbox


def deny(fn):
    try:
        fn()
    except frappe.PermissionError:
        return
    raise AssertionError("Expected permission denial")


def invalid(fn):
    try:
        fn()
    except frappe.ValidationError:
        return
    raise AssertionError("Expected validation rejection")


def candidate_select_options():
    """Exercise new Select values in this process without migrating the live site."""
    root = Path(__file__).resolve().parents[1] / "onechat/onechat/doctype"
    for dt, field in ((t.ACTIVITY, "kind"), (t.MEMBER, "member_role")):
        slug = dt.lower().replace(" ", "_")
        data = json.loads((root / slug / (slug + ".json")).read_text())
        options = next(f["options"] for f in data["fields"] if f["fieldname"] == field)
        frappe.get_meta(dt).get_field(field).options = options


def run():
    assert frappe.session.user == "Administrator"
    candidate_select_options()
    tag = "B111-" + secrets.token_hex(8)
    users = [u for u in v.app_users() if t.registered(u) and not session.is_admin(u)]
    assert len(users) >= 3, "Need three registered ordinary agents"
    a, b, c = users[:3]
    tables = [v.CONTACT, "OneChat Message", v.MEMBER, "OneChat Team", *t.TABLES, media.ATTACHMENT, push_outbox.DELIVERY]
    before = {dt: frappe.db.count(dt) for dt in tables}

    def insert(dt, name, **fields):
        doc = frappe.get_doc({"doctype": dt, **fields})
        doc.name = name
        doc.db_insert()
        return name

    def contact(suffix, owner=None, team=None, account=None):
        return insert(v.CONTACT, tag + suffix, contact_name=tag + suffix,
                      assigned_to=owner, team=team, whatsapp_account=account,
                      disable=0, channel="WhatsApp")

    def check(user, expected, denied):
        frappe.set_user(user)
        frappe.local.onechat_visibility_mode = v.TEAM
        assert all(v.recipient(name, user) for name in expected)
        assert all(not v.recipient(name, user) for name in denied)
        native = set(frappe.get_list(v.CONTACT, filters={"name": ["in", expected + denied]}, pluck="name"))
        assert native == set(expected), ("native list mismatch", len(native), len(expected))
        assert {r.name for r in inbox.conversations(search=tag)} == set(expected)
        for name in denied:
            deny(lambda: inbox.conversation(name))
            deny(lambda: inbox.messages(name))
        assert set(v.visible_contacts(expected + denied)["names"]) == set(expected)

    try:
        with patch.object(frappe, "publish_realtime") as publish, patch.object(push_outbox, "enqueue"):
            ta = insert("OneChat Team", tag + "-A", team_name=tag + "-A")
            tb = insert("OneChat Team", tag + "-B", team_name=tag + "-B")
            for index, (user, team) in enumerate(((a, ta), (b, ta), (c, tb))):
                insert(v.MEMBER, tag + str(index), user=user, parent=team,
                       parenttype="OneChat Team", parentfield="members", idx=index + 1)
            pool = contact("-pool")
            team_a = contact("-team-a", team=ta)
            assigned_a = contact("-assigned-a", owner=b, team=ta)
            own = contact("-own", owner=a)
            team_b = contact("-team-b", team=tb)
            assigned_b = contact("-assigned-b", owner=c, team=tb)
            blocked = contact("-blocked", team=ta, account=tag + "-account")
            frappe.local.onechat_account_teams = {tag + "-account": {tb}}
            check(a, [pool, team_a, assigned_a, own], [team_b, assigned_b, blocked])
            check(c, [pool, team_b, assigned_b], [team_a, assigned_a, own, blocked])
            frappe.set_user("Administrator")
            open_message = insert("OneChat Message", tag + "-open-msg", whatsapp_contact=team_a, content_type="text")
            hidden_message = insert("OneChat Message", tag + "-hidden-msg", whatsapp_contact=team_a,
                                    whatsapp_account=tag + "-account", content_type="text")
            frappe.set_user(a)
            assert set(frappe.get_list("OneChat Message", filters={"name": ["in", [open_message, hidden_message]]}, pluck="name")) == {open_message}
            assert session.can_read("OneChat Message", open_message)
            assert not session.can_read("OneChat Message", hidden_message)
            assert {row.name for row in inbox.messages(team_a)["messages"]} == {open_message}
            print("external_team_pool_native_list_rpc_scope PASS")
            print("external_account_specific_message_history PASS")
            frappe.set_user(a)
            assert not v.allowed({"assigned_to": None, "team": None}, "Guest")
            publish.reset_mock()
            v.broadcast("b111_probe", {"secret": tag}, assigned_a, "unused", removed={"removed": assigned_a})
            calls = publish.call_args_list
            assert calls and all(not call.kwargs.get("room") for call in calls)
            for user in (a,b):
                assert any(call.kwargs.get("user")==user and call.args[0] in ("b111_probe","onechat_access_changed") for call in calls)
            for call in calls:
                if call.args[0]=="b111_probe":
                    assert call.kwargs.get("user") != c
                else:
                    assert call.args == ("onechat_access_changed", {})
            print("external_realtime_recipient_scope PASS")
            thread = api.create_group([b, c], tag, "Channel", secrets.token_hex(16))["name"]
            invalid(lambda: governance.leave(thread))
            governance.set_role(thread, b, "Moderator")
            frappe.set_user(b)
            deny(lambda: governance.set_role(thread, c, "Moderator"))
            deny(lambda: governance.transfer_ownership(thread, c))
            frappe.set_user(a)
            encoded = base64.b64encode(b"synthetic private attachment").decode()
            sent = media.send(thread, "private.txt", encoded, secrets.token_hex(16), caption=tag)
            frappe.set_user(b)
            assert media.fetch(thread, sent["name"])["payload"] == encoded
            assert alerts.eligible(sent["name"], b)
            with patch.object(push_policy, "permitted", return_value={"internal_messages": True}):
                assert push_policy.eligible("internal_message", sent["name"], b)
                frappe.set_user(a)
                publish.reset_mock()
                api.remove_member(thread, b)
                assert any(call.args == ("onechat_internal_access_changed", {}) and call.kwargs.get("user") == b for call in publish.call_args_list)
                assert not alerts.eligible(sent["name"], b)
                assert not push_policy.eligible("internal_message", sent["name"], b)
                frappe.set_user(b)
                deny(lambda: media.fetch(thread, sent["name"]))
                deny(lambda: search.messages(thread, tag))
                frappe.set_user(a)
                api.add_member(thread, b)
                frappe.set_user(b)
                deny(lambda: media.fetch(thread, sent["name"]))
                assert not push_policy.eligible("internal_message", sent["name"], b)
                frappe.set_user(a)
            print("private_attachment_search_push_revocation_and_rejoin PASS")
            assert next(m for m in t.describe(*t.access(thread, a)[:2])["members"] if m["user"] == b)["role"] == "Member"
            governance.set_role(thread, b, "Moderator")
            governance.transfer_ownership(thread, b)
            governance.leave(thread)
            deny(lambda: api.timeline(thread))
            frappe.set_user(b)
            assert next(m for m in t.describe(*t.access(thread, b)[:2])["members"] if m["user"] == b)["role"] == "Owner"
            invalid(lambda: governance.leave(thread))
            frappe.set_user("Administrator")
            deny(lambda: api.timeline(thread))
            print("private_channel_owner_moderator_leave_and_admin_denial PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert all(frappe.db.count(dt) == n for dt, n in before.items())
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

