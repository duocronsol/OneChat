"""Real-schema membership audit acceptance; no provider or browser traffic."""
import secrets
import sys
from unittest.mock import patch

import frappe
from onechat.collaboration import api, audit, governance, channels, threads as t, keys
from onechat.inbox import visibility
from onechat.workspace import push_outbox
from check_isolated_security_site import fixture_agents, SITE
from check_conversation_security_site import deny


def run():
    assert frappe.local.site==SITE and audit.ready()
    fixture_agents()
    a,b,c=visibility.app_users()[:3]
    tag="audit-"+secrets.token_hex(8)
    try:
        with patch.object(frappe,"publish_realtime"), patch.object(push_outbox,"enqueue"):
            frappe.set_user(a)
            group=api.create_group([b],tag,"Group",secrets.token_hex(16))["name"]
            initial=api.timeline(group)["rows"]
            assert len(initial)==2 and all(r["membership_audit"]["reason"]=="created" for r in initial)
            assert {r["membership_audit"]["new_role"] for r in initial}=={"Owner","Member"}
            print("new_thread_initial_membership_audit PASS")
            governance.set_role(group,b,"Moderator")
            entry=api.timeline(group)["rows"][-1]
            assert entry["membership_audit"]["reason"]=="role_changed"
            assert entry["membership_audit"]["previous_role"]=="Member" and entry["membership_audit"]["new_role"]=="Moderator"
            assert not {"membership_target","actor_identity","user"} & set(entry["membership_audit"])
            assert entry["membership_audit"]["target"]
            print("role_transition_metadata_and_private_projection PASS")
            api.add_member(group,c)
            frappe.set_user(c)
            joined=api.timeline(group)
            assert len(joined["rows"])==1 and joined["rows"][0]["membership_audit"]["reason"]=="invited"
            assert joined["rows"][0]["sequence"]>joined["joined_seq"]
            frappe.set_user(a)
            api.remove_member(group,c)
            removed=api.timeline(group)["rows"][-1]
            assert removed["membership_audit"]["reason"]=="removed"
            frappe.set_user(c)
            deny(lambda:api.timeline(group))
            frappe.set_user(a)
            api.add_member(group,c)
            frappe.set_user(c)
            rows=api.timeline(group)["rows"]
            assert len(rows)==1 and rows[0]["membership_audit"]["reason"]=="invited"
            assert removed["name"] not in {r["name"] for r in rows}
            print("audit_history_respects_membership_and_rejoin_cutoff PASS")
            frappe.set_user(a)
            governance.transfer_ownership(group,b)
            last=api.timeline(group)["rows"][-1]
            assert last["membership_audit"]["reason"]=="ownership_transfer"
            assert last["membership_audit"]["previous_role"]=="Moderator"
            assert last["membership_audit"]["new_role"]=="Owner"
            governance.leave(group)
            frappe.set_user(b)
            assert api.timeline(group)["rows"][-1]["membership_audit"]["reason"]=="left"
            print("ownership_transfer_and_voluntary_leave_audited PASS")
            frappe.conf.onechat_public_channels_enabled=1
            public=channels.create(tag,secrets.token_hex(16))["name"]
            frappe.set_user(c)
            channels.join(public)
            assert api.timeline(public)["rows"][-1]["membership_audit"]["reason"]=="self_join"
            frappe.set_user("Administrator")
            deny(lambda:api.timeline(group))
            print("public_self_join_audit_and_admin_denial PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert frappe.db.count(t.THREAD)==0 and frappe.db.count("OneChat User")==0
    print("membership_audit_fixtures_rolled_back PASS")


if __name__=="__main__":
    frappe.init(site=SITE,sites_path=sys.argv[1])
    frappe.connect()
    frappe.set_user("Administrator")
    try:
        run()
    finally:
        frappe.db.rollback()
        frappe.destroy()
