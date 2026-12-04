"""Isolated database acceptance: team-restricted channels, no provider calls."""
import secrets
import sys
from unittest.mock import patch

import frappe
from onechat.collaboration import api, channels, channel_policy, alerts, governance, media, search, threads as t
from onechat.inbox import visibility
from onechat.workspace import push_outbox
from check_isolated_security_site import fixture_agents, SITE
from check_conversation_security_site import deny, invalid


def run():
    assert frappe.local.site == SITE and channel_policy.ready()
    fixture_agents()
    a,b,c=visibility.app_users()[:3]
    tag="restricted-"+secrets.token_hex(8)
    try:
        with patch.object(frappe,"publish_realtime") as emit, patch.object(push_outbox,"enqueue"):
            team=frappe.get_doc({"doctype":"OneChat Team","team_name":tag,
                "members":[{"user":a},{"user":b}]}).insert(ignore_permissions=True)
            frappe.conf.onechat_public_channels_enabled=1
            frappe.set_user(a)
            assert api.status()["restricted_channels"]
            assert [r.name for r in channels.eligible_teams()["rows"]]==[team.name]
            public=channels.create(tag+" team",secrets.token_hex(16),team=team.name)["name"]
            old=api.send_message(public,tag+" before",secrets.token_hex(16))["name"]
            frappe.set_user(c)
            assert not channels.discover(tag)["rows"] and not channels.eligible_teams()["rows"]
            deny(lambda:channels.create(tag,secrets.token_hex(16),team=team.name))
            deny(lambda:channels.join(public))
            deny(lambda:api.timeline(public))
            frappe.set_user(a)
            deny(lambda:api.add_member(public,c))
            print("restricted_discovery_creation_and_invitation_scope PASS")
            frappe.set_user(b)
            assert channels.discover(tag)["rows"][0]["name"]==public
            deny(lambda:api.timeline(public))
            channels.join(public)
            assert old not in {r["name"] for r in api.timeline(public)["rows"]}
            frappe.set_user(a)
            new=api.send_message(public,tag+" after",secrets.token_hex(16))["name"]
            frappe.set_user(b)
            assert alerts.eligible(new,b)
            assert api.inbox_counts()["unread"]==1
            assert public in {r["name"] for r in api.list_threads()["rows"]}
            print("eligible_explicit_join_and_history_cutoff PASS")
            frappe.set_user(a)
            governance.set_role(public,b,"Moderator")
            frappe.set_user("Administrator")
            team.reload()
            team.set("members",[{"user":a}])
            emit.reset_mock()
            team.save(ignore_permissions=True)
            assert any(x.args==("onechat_internal_access_changed",{}) and x.kwargs.get("user")==b for x in emit.call_args_list)
            frappe.set_user(b)
            deny(lambda:api.timeline(public))
            deny(lambda:search.messages(public,tag))
            deny(lambda:api.send_message(public,tag,secrets.token_hex(16)))
            assert not alerts.eligible(new,b)
            assert not alerts.pending()["rows"]
            assert api.inbox_counts()["open"]==0
            assert not api.list_threads()["rows"] and not channels.discover(tag)["rows"]
            print("team_removal_revokes_timeline_search_send_alerts_counts PASS")
            frappe.set_user(a)
            gap=api.send_message(public,tag+" gap",secrets.token_hex(16))["name"]
            frappe.set_user("Administrator")
            team.reload()
            team.set("members",[{"user":a},{"user":b}])
            team.save(ignore_permissions=True)
            frappe.set_user(b)
            deny(lambda:api.timeline(public))
            channels.join(public)
            data=api.timeline(public)
            assert not {old,new,gap}&{r["name"] for r in data["rows"]}
            assert next(m for m in data["thread"]["members"] if m["self"])["role"]=="Member"
            print("team_readdition_requires_join_and_resets_history_and_role PASS")
            frappe.set_user("Administrator")
            invalid(lambda:team.on_trash())
            print("linked_team_deletion_guard PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert frappe.db.count(t.THREAD)==0 and frappe.db.count("OneChat User")==0
    print("restricted_channel_fixtures_rolled_back PASS")


if __name__=="__main__":
    frappe.init(site=SITE,sites_path=sys.argv[1])
    frappe.connect()
    frappe.set_user("Administrator")
    try:
        run()
    finally:
        frappe.db.rollback()
        frappe.destroy()
