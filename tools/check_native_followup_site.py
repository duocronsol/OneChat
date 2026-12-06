"""Disposable DB only: personal follow-up flags never cross membership boundaries."""
import secrets
from unittest.mock import patch
import frappe
from check_isolated_security_site import SITE,fixture_agents
from onechat.collaboration import api,threads as t,channels,governance
from onechat.inbox import visibility


def deny(fn,kind=frappe.PermissionError):
    try:fn()
    except kind:return
    raise AssertionError("Expected rejection")


def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User") and t.follow_up_ready()
    tables=(t.THREAD,t.MEMBER,t.ACTIVITY,t.IDENTITY,"OneChat User","User","OneChat Contact","OneChat Message")
    counts={dt:frappe.db.count(dt) for dt in tables}
    def nonce():return secrets.token_hex(16)
    try:
        with patch.object(frappe,"publish_realtime") as event:
            fixture_agents()
            a,b,c=visibility.app_users()[:3]
            frappe.set_user(a)
            dm=t.get_or_create_dm(a,b)
            group=api.create_group([b],"Synthetic followup group","Group",nonce())["name"]
            channel=api.create_group([b],"Synthetic followup channel","Channel",nonce())["name"]
            assert api.inbox_counts()["followups"]==0
            for thread in (dm,group,channel):
                before=api.timeline(thread)
                event.reset_mock()
                assert api.set_preference(thread,"follow_up",1)=={"follow_up":True}
                assert event.call_count==1 and event.call_args.kwargs["user"]==a
                assert event.call_args.kwargs["after_commit"] is True
                assert api.set_preference(thread,"follow_up",1)=={"follow_up":True}
                after=api.timeline(thread)
                assert after["follow_up"] and after["follow_up_supported"]
                assert after["rows"]==before["rows"] and after["read_seq"]==before["read_seq"]
            assert api.inbox_counts()["followups"]==3
            for kind,thread in (("DM",dm),("Group",group),("Channel",channel)):
                assert api.inbox_counts()["by_kind"][kind]["followups"]==1
                assert [r["name"] for r in api.list_threads(view="followups",kind=kind)["rows"]]==[thread]
            assert not api.list_threads(view="followups",query="nonexistent")["rows"]
            frappe.set_user(b)
            assert api.inbox_counts()["followups"]==0
            assert not api.timeline(dm)["follow_up"]
            assert not api.list_threads(view="followups")["rows"]
            api.set_preference(group,"follow_up",1)
            frappe.set_user(c)
            deny(lambda:api.set_preference(dm,"follow_up",1))
            assert not api.list_threads(view="followups")["rows"]
            frappe.set_user(a)
            api.set_preference(dm,"follow_up",0)
            assert api.inbox_counts()["followups"]==2
            deny(lambda:api.set_preference(dm,"follow_up","invalid"),frappe.ValidationError)
            api.remove_member(group,b)
            frappe.set_user(b)
            deny(lambda:api.timeline(group))
            assert api.inbox_counts()["followups"]==0
            frappe.set_user(a)
            api.add_member(group,b)
            frappe.set_user(b)
            assert not api.timeline(group)["follow_up"]
            api.set_preference(channel,"follow_up",1)
            governance.leave(channel)
            assert api.inbox_counts()["followups"]==0
            frappe.set_user(a)
            api.add_member(channel,b)
            frappe.set_user(b)
            assert not api.timeline(channel)["follow_up"]
            print("Private flags, grouped counts/filter, no timeline side effects, nonmember rejection and rejoin reset PASS")
            # Old schema compatibility: hide capability and never query the absent field.
            with patch.object(t,"follow_up_ready",return_value=False):
                assert not api.timeline(dm)["follow_up_supported"]
                assert not api.list_threads(view="followups")["rows"]
                assert api.inbox_counts()["followups"]==0
                deny(lambda:api.set_preference(dm,"follow_up",1),frappe.ValidationError)
            print("Pre-migration compatibility PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("Synthetic fixtures rolled back PASS")
