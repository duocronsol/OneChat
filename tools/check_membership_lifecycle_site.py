"""SEC-08/09 isolated employee offboarding, ownership recovery and DM history tests."""
import secrets
import sys
from unittest.mock import patch

import frappe
from frappe.utils import now_datetime
from onechat.collaboration import api, governance, alerts, search, threads as t, keys, lifecycle
from onechat.calling import internal_sessions as calls, internal_signal, session_state
from onechat.inbox import visibility
from onechat.workspace import push_outbox
from check_isolated_security_site import fixture_agents, SITE
from check_conversation_security_site import deny, invalid


def run():
    assert frappe.local.site==SITE
    fixture_agents()
    a,b,c=visibility.app_users()[:3]
    tag="lifecycle-"+secrets.token_hex(8)
    try:
        with patch.object(frappe,"publish_realtime") as emit, patch.object(push_outbox,"enqueue"):
            frappe.set_user(a)
            group=api.create_group([b,c],tag,"Group",secrets.token_hex(16))["name"]
            governance.set_role(group,b,"Moderator")
            deny(lambda:governance.recover_ownership(group))
            dm=api.open_dm(b)["name"]
            before=api.send_message(dm,tag+" private",secrets.token_hex(16))["name"]
            # Synthetic ledger only; no real call, signaling or credentials.
            call_name=secrets.token_hex(32)
            call=frappe.get_doc({"doctype":calls.DOCTYPE,"session_key":call_name,
                "thread":dm,"transport":"Internal","caller":a,"callee":b,
                "caller_extension":"1001","callee_extension":"1002","status":"Ringing",
                "deadline":session_state.phase_deadline("Ringing",now_datetime())})
            call.name=call_name
            call.db_insert()
            from onechat.collaboration import activity
            activity.project_call(call)
            assert internal_signal.current_membership(call)
            print("initial_membership_and_call_interval PASS")
            frappe.set_user("Administrator")
            agent=frappe.get_doc("OneChat User",frappe.db.get_value("OneChat User",{"user":a},"name"))
            assert agent.user==a and agent.enabled, "Fixture agent mismatch"
            agent.enabled=0
            emit.reset_mock()
            assert t.ready(), "Lifecycle schema not ready before native save"
            with patch.object(lifecycle,"offboard",wraps=lifecycle.offboard) as cleanup:
                agent.save(ignore_permissions=True)
                cleanup.assert_called_once_with(a)
            assert agent.user==a, "Agent link changed on save"
            assert not frappe.db.get_value("OneChat User",agent.name,"enabled"), "Disabled flag was not persisted"
            ident=frappe.db.get_value(t.IDENTITY,{"user":a},"name")
            assert not frappe.db.get_value(t.MEMBER,keys.member_key(group,ident),"active"), ("Membership remains active", type(agent).__module__, bool(agent.enabled), bool(agent.get_doc_before_save()), [x.args[0] for x in emit.call_args_list if x.args])
            assert not frappe.db.get_value(t.MEMBER,keys.member_key(dm,ident),"active")
            assert not internal_signal.current_membership(call)
            assert any(x.args==("onechat_internal_access_changed",{}) and x.kwargs.get("user")==a for x in emit.call_args_list), "Missing targeted revocation after disabled save"
            print("native_disable_closes_all_memberships_and_call_interval PASS")
            frappe.set_user(a)
            deny(lambda:api.timeline(group))
            deny(lambda:api.timeline(dm))
            frappe.set_user(c)
            deny(lambda:governance.recover_ownership(group))
            frappe.set_user(b)
            governance.recover_ownership(group)
            assert next(m for m in api.timeline(group)["thread"]["members"] if m["self"])["role"]=="Owner"
            assert api.timeline(dm)["thread"]["can_post"] is False
            invalid(lambda:api.send_message(dm,"blocked",secrets.token_hex(16)))
            print("moderator_only_recovery_and_inactive_dm_read_only PASS")
            frappe.set_user("Administrator")
            agent.reload()
            agent.enabled=1
            agent.save(ignore_permissions=True)
            frappe.set_user(a)
            deny(lambda:api.timeline(group))
            deny(lambda:api.timeline(dm))
            frappe.set_user(b)
            assert api.open_dm(a)["can_post"] is False
            frappe.set_user(a)
            assert api.open_dm(b)["can_post"] is True
            assert before not in {r["name"] for r in api.timeline(dm)["rows"]}
            assert not internal_signal.current_membership(call)
            deny(lambda:internal_signal.locked(call_name,a))
            print("reactivation_requires_own_dm_reopen_without_old_call_or_history PASS")
            frappe.set_user(b)
            after=api.send_message(dm,tag+" after",secrets.token_hex(16))["name"]
            frappe.set_user(a)
            assert after in {r["name"] for r in api.timeline(dm)["rows"]}
            assert alerts.eligible(after,a)
            frappe.set_user(b)
            api.add_member(group,a)
            frappe.set_user(a)
            assert next(m for m in api.timeline(group)["thread"]["members"] if m["self"])["role"]=="Member"
            print("reinvitation_resets_privileges_and_new_messages_work PASS")
            frappe.set_user(b)
            internal_signal.locked(call_name,b)
            assert frappe.db.get_value(calls.DOCTYPE,call_name,"status") in session_state.FINAL
            print("remaining_peer_terminates_revoked_call PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert frappe.db.count(t.THREAD)==0 and frappe.db.count("OneChat User")==0
    print("membership_lifecycle_fixtures_rolled_back PASS")


if __name__=="__main__":
    frappe.init(site=SITE,sites_path=sys.argv[1])
    frappe.connect()
    frappe.set_user("Administrator")
    try:
        run()
    finally:
        frappe.db.rollback()
        frappe.destroy()
