"""Rollback-only actual site checks. No push, socket sends, or actual media."""
import secrets
from unittest.mock import patch
import frappe
from frappe.utils import now_datetime,add_to_date
from onechat.calling import extensions,internal_sessions as calls,reservations
from onechat.collaboration import api,alerts,threads as t
from onechat.workspace import push_policy,push_outbox,notifications

def nonce():return secrets.token_hex(16)
def denied(fn):
    try:fn()
    except frappe.PermissionError:return
    raise AssertionError("Permission denied expected")
def run():
    users=[r for r in extensions.directory()["rows"] if t.registered(r["user"]) and r["extension"]]
    assert len(users)>=3
    a,b,c=users[:3]; A,B,C=[r["user"] for r in (a,b,c)]
    tables=(*t.TABLES,calls.DOCTYPE,"OneChat Message","OneChat Voice Call","OneChat Push Delivery")
    counts={dt:frappe.db.count(dt) for dt in tables}
    try:
        with patch.object(frappe,"publish_realtime") as realtime,patch.object(push_outbox,"enqueue") as enqueue:
            frappe.set_user(A)
            group=api.create_group([B],"Alert verification", "Group",nonce())["name"]
            request=nonce()
            row=api.send_message(group,"Synthetic alert",request)
            assert api.send_message(group,"Synthetic alert",request)==row
            enqueue.assert_called_once_with("internal_message",row["name"])
            assert any(x.args[0]=="onechat_internal_message" and x.kwargs["user"]==B and x.args[1]=={} for x in realtime.call_args_list)
            assert alerts.eligible(row["name"],B) and not alerts.eligible(row["name"],A) and not alerts.eligible(row["name"],C)
            with patch.object(push_policy,"permitted",return_value={"internal_messages":1}):
                assert push_policy.eligible("internal_message",row["name"],B)
                assert not push_policy.eligible("internal_message",row["name"],C)
            epoch,until=push_outbox.event_window("internal_message",row["name"])
            assert epoch and until>now_datetime()
            frappe.set_user(B)
            assert any(r["thread"]==group for r in alerts.pending()["rows"])
            api.set_preference(group,"muted",1)
            assert not alerts.eligible(row["name"],B)
            assert not any(r["thread"]==group for r in alerts.pending()["rows"])
            api.set_preference(group,"muted",0)
            assert alerts.eligible(row["name"],B)
            api.mark_read(group,row["activity_seq"])
            assert not alerts.eligible(row["name"],B)
            assert not any(r["thread"]==group for r in alerts.pending()["rows"])
            frappe.set_user(A)
            second=api.send_message(group,"Synthetic alert 2",nonce())
            api.remove_member(group,B)
            assert not alerts.eligible(second["name"],B)
            frappe.set_user(B)
            assert not any(r["thread"]==group for r in alerts.pending()["rows"])
            print("internal_alert_mute_read_revoke_idempotence_generic_push",True)
            frappe.set_user("Administrator")
            for user in (A,B):
                frappe.db.set_value("OneChat User",{"user":user},"availability","Available",update_modified=False)
            row=calls.create(A,b["extension"],nonce())
            assert reservations.capacity_conflict(A,"",now_datetime(),locking=True)=="active"
            assert reservations.capacity_conflict(B,"",now_datetime(),locking=True)=="active"
            frappe.db.set_value(calls.DOCTYPE,row["name"],"deadline",add_to_date(now_datetime(),seconds=-1))
            # Sweep normally commits each session; patch commit for rollback-only test.
            with patch.object(frappe.db,"commit"):
                calls.expire_pending()
            assert calls.get(row["name"],A)["status"]=="Missed"
            assert reservations.capacity_conflict(A,"",now_datetime(),locking=True) is None
            assert reservations.capacity_conflict(B,"",now_datetime(),locking=True) is None
            print("shared_capacity_and_expired_session_release",True)
            assert notifications.DEFAULTS["events"]["internal_messages"]
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("all_synthetic_rows_rolled_back",True)

if __name__=="__main__":
    import sys
    frappe.init(site=sys.argv[1],sites_path=sys.argv[2])
    frappe.connect()
    frappe.set_user("Administrator")
    try:run()
    finally:frappe.destroy()
