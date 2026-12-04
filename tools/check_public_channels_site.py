"""Isolated public channel lifecycle checks; no login or provider traffic."""
import secrets
import sys
from unittest.mock import patch

import frappe
from onechat.collaboration import api, channels, governance, search, threads as t
from onechat.inbox import visibility
from onechat.workspace import push_outbox
from check_isolated_security_site import fixture_agents, SITE
from check_conversation_security_site import deny, invalid


def run():
    assert frappe.local.site == SITE
    assert frappe.db.has_column(t.THREAD,"channel_visibility")
    assert frappe.db.has_column(t.MEMBER,"join_blocked")
    fixture_agents()
    a,b,c = visibility.app_users()[:3]
    tag = "public-" + secrets.token_hex(8)
    try:
        with patch.object(frappe, "publish_realtime") as emit, patch.object(push_outbox,"enqueue"):
            frappe.set_user(a)
            frappe.conf.onechat_public_channels_enabled=0
            assert not api.status()["public_channels"]
            deny(lambda: channels.discover())
            frappe.conf.onechat_public_channels_enabled=1
            assert api.status()["public_channels"]
            nonce=secrets.token_hex(16)
            private=api.create_group([c],tag+" private","Channel",secrets.token_hex(16))["name"]
            public=channels.create(tag,nonce)["name"]
            assert channels.create(tag,nonce)["name"]==public
            deny(lambda:channels.create(tag+" changed",nonce))
            print("explicit_public_creation_and_private_default PASS")
            old=api.send_message(public,"before join "+tag,secrets.token_hex(16))["name"]
            frappe.set_user(b)
            rows=channels.discover(tag)["rows"]
            assert rows==[{"name":public,"title":tag,"joined":False}]
            deny(lambda:channels.join(private))
            deny(lambda:api.timeline(public))
            deny(lambda:api.send_message(public,"not a member",secrets.token_hex(16)))
            assert channels.join(public)["name"]==public
            assert channels.join(public)["name"]==public
            assert old not in {r["name"] for r in api.timeline(public)["rows"]}
            assert not search.messages(public,tag)["rows"]
            print("discovery_without_implicit_access_and_join_cutoff PASS")
            frappe.set_user(a)
            new=api.send_message(public,"after join "+tag,secrets.token_hex(16))["name"]
            frappe.set_user(b)
            assert new in {r["name"] for r in api.timeline(public)["rows"]}
            governance.leave(public)
            deny(lambda:api.timeline(public))
            frappe.set_user(a)
            gap=api.send_message(public,"gap "+tag,secrets.token_hex(16))["name"]
            frappe.set_user(b)
            channels.join(public)
            assert not {old,new,gap}&{r["name"] for r in api.timeline(public)["rows"]}
            print("voluntary_leave_and_rejoin_cutoff PASS")
            frappe.set_user(a)
            governance.set_role(public,b,"Moderator")
            emit.reset_mock()
            api.remove_member(public,b)
            assert any(x.args==("onechat_internal_access_changed",{}) and x.kwargs.get("user")==b for x in emit.call_args_list)
            frappe.set_user(b)
            assert not channels.discover(tag)["rows"]
            deny(lambda:channels.join(public))
            deny(lambda:api.timeline(public))
            frappe.set_user(a)
            api.add_member(public,b)
            frappe.set_user(b)
            members=api.timeline(public)["thread"]["members"]
            assert next(m for m in members if m["self"])["role"]=="Member"
            assert channels.discover(tag)["rows"][0]["joined"]
            print("moderator_removal_blocks_self_join_and_invitation_resets_role PASS")
            frappe.set_user("Administrator")
            deny(lambda:channels.discover())
            deny(lambda:api.timeline(public))
            frappe.set_user(a)
            invalid(lambda:governance.leave(public))
            print("no_admin_bypass_or_owner_abandonment PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert frappe.db.count(t.THREAD)==0 and frappe.db.count("OneChat User")==0
    print("public_channel_fixtures_rolled_back PASS")


if __name__=="__main__":
    frappe.init(site=SITE,sites_path=sys.argv[1])
    frappe.connect()
    frappe.set_user("Administrator")
    try:
        run()
    finally:
        frappe.db.rollback()
        frappe.destroy()
