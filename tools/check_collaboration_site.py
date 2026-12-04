"""Rollback-only actual site test. Never dispatch socket/push/provider traffic."""
import secrets
import frappe
from unittest.mock import patch
from onechat.collaboration import api, threads as t
from onechat.calling import extensions, internal_sessions as calls

def deny(operation):
    try: operation()
    except frappe.PermissionError: return
    raise AssertionError("Unauthorized operation accepted")

def invalid(operation):
    try: operation()
    except frappe.ValidationError: return
    raise AssertionError("Invalid operation accepted")

def execute():
    assert frappe.session.user=="Administrator"
    assert t.ready()
    counts={dt:frappe.db.count(dt) for dt in (*t.TABLES,calls.DOCTYPE,"OneChat Message","OneChat Voice Call","OneChat Conversation")}
    users=[r for r in extensions.directory()["rows"] if r["extension"] and t.registered(r["user"])]
    assert len(users)>=3
    a,b,c=users[:3]
    A,B,C=[r["user"] for r in (a,b,c)]
    old=frappe.conf.get("onechat_internal_collaboration_enabled")
    frappe.conf.onechat_internal_collaboration_enabled=1
    try:
        with patch.object(frappe,"publish_realtime"):
            for u in (A,B,C):
                frappe.db.set_value("OneChat User",{"user":u},"availability","Available",update_modified=False)
            frappe.set_user(A)
            dm=api.open_dm(B)["name"]
            nonce=secrets.token_hex(16)
            first=api.send_message(dm,"Internal test <literal>",nonce)
            assert api.send_message(dm,"Internal test <literal>",nonce)==first
            invalid(lambda:api.send_message(dm,"different",nonce))
            assert api.timeline(dm)["rows"][-1]["body"]=="Internal test <literal>"
            frappe.set_user(B)
            assert api.open_dm(A)["name"]==dm
            unread=next(r for r in api.list_threads()["rows"] if r["name"]==dm)
            assert unread["unread"]>=1
            api.mark_read(dm,first["activity_seq"])
            assert next(r for r in api.list_threads()["rows"] if r["name"]==dm)["unread"]==0
            frappe.set_user(C)
            deny(lambda:api.timeline(dm))
            deny(lambda:api.send_message(dm,"no",secrets.token_hex(16)))
            deny(lambda:api.mark_read(dm,first["activity_seq"]))
            assert dm not in [r["name"] for r in api.list_threads()["rows"]]
            frappe.set_user("Administrator")
            deny(lambda:api.timeline(dm))
            print("canonical_dm_nonce_acl_and_per_user_read",True)
            row=calls.create(A,b["extension"],secrets.token_hex(16))
            assert row["thread"]==dm
            key=row["name"]
            assert calls.participant_action(key,B,"accept")["status"]=="Connecting"
            calls.service_action(key,"media_connected")
            calls.participant_action(key,A,"hangup")
            frappe.set_user(A)
            call_rows=[r for r in api.timeline(dm)["rows"] if r["kind"]=="Call"]
            assert len(call_rows)==1 and call_rows[0]["call_status"]=="Completed"
            assert not api.timeline(dm)["rows"][-1].get("call_session")
            print("same_dm_call_projection_and_terminal_update",True)
            group=api.create_group([B],"Synthetic private group","Group",secrets.token_hex(16))["name"]
            secret=api.send_message(group,"Before member joins",secrets.token_hex(16))
            assert t.exact_groups(A,[B])==[group]
            group2=api.create_group([B],"Other private group","Group",secrets.token_hex(16))["name"]
            assert set(t.exact_groups(A,[B]))=={group,group2}
            ch1=api.create_group([B],"Synthetic channel one","Channel",secrets.token_hex(16))["name"]
            ch2=api.create_group([B],"Synthetic channel two","Channel",secrets.token_hex(16))["name"]
            assert ch1!=ch2 and set(t.exact_groups(A,[B]))=={group,group2}
            frappe.set_user(B)
            deny(lambda:api.add_member(group,C))
            frappe.set_user(A)
            deny(lambda:api.add_member(dm,C))
            api.add_member(group,C)
            assert t.exact_groups(A,[B,C])==[group]
            after=api.send_message(group,"After join",secrets.token_hex(16))
            frappe.set_user(C)
            rows=api.timeline(group)["rows"]
            assert after["name"] in [r["name"] for r in rows] and secret["name"] not in [r["name"] for r in rows]
            frappe.set_user(A)
            api.remove_member(group,C)
            frappe.set_user(C)
            deny(lambda:api.timeline(group))
            assert group not in [r["name"] for r in api.list_threads()["rows"]]
            frappe.set_user(A)
            api.send_message(group,"While removed",secrets.token_hex(16))
            api.add_member(group,C)
            final=api.send_message(group,"After rejoin",secrets.token_hex(16))
            frappe.set_user(C)
            rows=api.timeline(group)["rows"]
            assert final["name"] in [r["name"] for r in rows] and after["name"] not in [r["name"] for r in rows]
            print("group_identity_ambiguous_roster_membership_revocation_rejoin_history",True)
            # Pagination at 40, strict before cursor and read cursor bound.
            frappe.set_user(A)
            for i in range(42): api.send_message(ch1,"Page "+str(i),secrets.token_hex(16))
            page=api.timeline(ch1)
            assert len(page["rows"])==40 and page["next"]
            older=api.timeline(ch1,page["next"])
            assert len(older["rows"])==2 and older["rows"][-1]["sequence"]<page["rows"][0]["sequence"]
            invalid(lambda:api.mark_read(ch1,999999))
            print("bounded_timeline_and_cursor",True)
    finally:
        frappe.set_user("Administrator")
        frappe.conf.onechat_internal_collaboration_enabled=old
        frappe.db.rollback()
    assert all(frappe.db.count(dt)==count for dt,count in counts.items())
    print("all_test_rows_rolled_back_and_external_counts_unchanged",True)

if __name__=="__main__":
    import sys
    frappe.init(site=sys.argv[1],sites_path=sys.argv[2])
    frappe.connect()
    frappe.set_user("Administrator")
    try:execute()
    finally:frappe.destroy()
