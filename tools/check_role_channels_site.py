"""Real-schema restricted role channel tests; optional department must fail closed."""
import secrets
import sys
from unittest.mock import patch

import frappe
from onechat.collaboration import api, channels, channel_policy, alerts, search, threads as t
from onechat.inbox import visibility
from onechat.workspace import push_outbox
from check_isolated_security_site import fixture_agents, SITE
from check_conversation_security_site import deny, invalid


def run():
    assert frappe.local.site==SITE and channel_policy.role_ready()
    fixture_agents()
    a,b,c=visibility.app_users()[:3]
    tag="Role acceptance "+secrets.token_hex(8)
    try:
        with patch.object(frappe,"publish_realtime") as emit, patch.object(push_outbox,"enqueue"):
            role=frappe.get_doc({"doctype":"Role","role_name":tag}).insert(ignore_permissions=True)
            for user in (a,b):
                frappe.set_user("Administrator")
                doc=frappe.get_doc("User",user)
                doc.append("roles",{"role":role.name})
                doc.save(ignore_permissions=True)
                frappe.clear_cache(user=user)
            frappe.conf.onechat_public_channels_enabled=1
            frappe.set_user(a)
            assert api.status()["role_channels"]
            assert role.name in {r.name for r in channels.eligible_targets("Role restricted")["rows"]}
            channel=channels.create(tag,secrets.token_hex(16),role=role.name)["name"]
            deny(lambda:channels.create(tag,secrets.token_hex(16),role=role.name,team="not-a-team"))
            old=api.send_message(channel,"before join",secrets.token_hex(16))["name"]
            frappe.set_user(c)
            assert not channels.discover(tag)["rows"]
            deny(lambda:channels.join(channel))
            deny(lambda:channels.create(tag,secrets.token_hex(16),role=role.name))
            frappe.set_user(a)
            deny(lambda:api.add_member(channel,c))
            print("role_policy_discovery_creation_and_invitation_scope PASS")
            frappe.set_user(b)
            assert channels.discover(tag)["rows"][0]["name"]==channel
            channels.join(channel)
            assert old not in {r["name"] for r in api.timeline(channel)["rows"]}
            frappe.set_user(a)
            new=api.send_message(channel,"after join",secrets.token_hex(16))["name"]
            frappe.set_user(b)
            assert alerts.eligible(new,b) and api.inbox_counts()["open"]==1
            print("role_join_and_history_boundary PASS")
            frappe.set_user("Administrator")
            doc=frappe.get_doc("User",b)
            doc.set("roles",[{"role":r.role} for r in doc.roles if r.role!=role.name])
            emit.reset_mock()
            doc.save(ignore_permissions=True)
            frappe.clear_cache(user=b)
            assert any(x.args==("onechat_internal_access_changed",{}) and x.kwargs.get("user")==b for x in emit.call_args_list)
            frappe.set_user(b)
            deny(lambda:api.timeline(channel))
            deny(lambda:search.messages(channel,"after"))
            assert not alerts.eligible(new,b)
            assert not api.list_threads()["rows"] and not channels.discover(tag)["rows"]
            assert api.inbox_counts()["open"]==0
            print("native_user_role_removal_revokes_access_and_interval PASS")
            frappe.set_user(a)
            gap=api.send_message(channel,"gap",secrets.token_hex(16))["name"]
            frappe.set_user("Administrator")
            doc=frappe.get_doc("User",b)
            doc.append("roles",{"role":role.name})
            doc.save(ignore_permissions=True)
            frappe.clear_cache(user=b)
            frappe.set_user(b)
            deny(lambda:api.timeline(channel))
            channels.join(channel)
            assert not {old,new,gap}&{r["name"] for r in api.timeline(channel)["rows"]}
            print("role_restoration_requires_explicit_join PASS")
            frappe.set_user("Administrator")
            from onechat.collaboration import policy_lifecycle
            invalid(lambda:policy_lifecycle.protect_target(role))
            role.disabled=1
            role.save(ignore_permissions=True)
            frappe.set_user(b)
            deny(lambda:api.timeline(channel))
            assert not channels.discover(tag)["rows"]
            print("disabled_role_and_linked_target_guard PASS")
            if not channel_policy.department_ready():
                assert not api.status()["department_channels"]
                assert channels.eligible_targets("Department restricted")["rows"]==[]
                deny(lambda:channels.create(tag,secrets.token_hex(16),department="nonexistent"))
                print("absent_department_dependency_fails_closed PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert frappe.db.count(t.THREAD)==0 and frappe.db.count("OneChat User")==0
    print("role_channel_fixtures_rolled_back PASS")


if __name__=="__main__":
    frappe.init(site=SITE,sites_path=sys.argv[1])
    frappe.connect()
    frappe.set_user("Administrator")
    try:
        run()
    finally:
        frappe.db.rollback()
        frappe.destroy()
