"""Disposable database only: unread cursor and discovery privacy."""
import secrets
import frappe
from check_isolated_security_site import SITE,fixture_agents
from onechat.collaboration import api,activity,threads as t,channels
from onechat.inbox import visibility

def deny(fn,kind=frappe.PermissionError):
    try:fn()
    except kind:return
    raise AssertionError("Expected rejection")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User")
    tables=(t.THREAD,t.MEMBER,t.ACTIVITY,t.IDENTITY,"OneChat User","User")
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="native-capabilities-"+secrets.token_hex(6)
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        frappe.set_user(a)
        dm=t.get_or_create_dm(a,b)
        own=activity.post(dm,a,"Own message",secrets.token_hex(16))
        assert api.mark_unread(dm)["unread"] is False
        frappe.set_user(b)
        incoming=activity.post(dm,b,"Incoming message",secrets.token_hex(16))
        frappe.set_user(a)
        seq=api.timeline(dm)["rows"][-1]["sequence"]
        assert api.mark_read(dm,seq)["sequence"]==seq
        result=api.mark_unread(dm)
        assert result=={"sequence":seq-1,"unread":True}
        assert api.mark_unread(dm)==result
        assert api.list_threads(view="unread",kind="DM")["rows"][0]["name"]==dm
        frappe.set_user(c)
        deny(lambda:api.mark_unread(dm))
        frappe.set_user(b)
        assert api.timeline(dm)["read_seq"]!=seq-1 or api.mark_unread(dm)["unread"]
        # System-originated call activity must use the same unread predicate
        # for row badges, filters, counts and explicit mark-unread.
        from onechat.collaboration import keys
        frappe.set_user(a)
        doc,ident,_member=t.access(dm,a,lock=True)
        api.mark_read(dm,doc.activity_seq)
        system_call=activity.append(doc,keys.digest("test:system-call",tag),"Call",call_status="Missed")
        frappe.db.set_value(t.ACTIVITY,system_call.name,"actor_identity",None,update_modified=False)
        assert frappe.db.get_value(t.ACTIVITY,system_call.name,"actor_identity") is None
        assert api.list_threads(kind="DM")["rows"][0]["unread"]==1
        assert api.list_threads(view="unread",kind="DM")["rows"][0]["name"]==dm
        assert api.inbox_counts()["by_kind"]["DM"]["unread"]==1
        assert api.mark_read(dm,system_call.activity_seq)["sequence"]==system_call.activity_seq
        assert api.inbox_counts()["by_kind"]["DM"]["unread"]==0
        assert api.mark_unread(dm)=={"sequence":system_call.activity_seq-1,"unread":True}
        assert api.inbox_counts()["by_kind"]["DM"]["unread"]==1
        assert api.list_threads(view="unread",kind="DM")["rows"][0]["unread"]==1
        frappe.set_user(c)
        assert not api.list_threads(view="unread",kind="DM")["rows"]
        deny(lambda:api.mark_unread(dm))
        print("System call unread badge/filter/count/mark-unread and nonmember denial PASS")
        # Private channel never appears in directory; filter retains scope.
        frappe.set_user(a)
        public=channels.create(tag+" public",secrets.token_hex(16))["name"]
        private=t.create_group(a,[b],tag+" private","Channel",secrets.token_hex(16))
        assert [r["name"] for r in channels.discover(tag,visibility="Public",joined_only=1)["rows"]]==[public]
        frappe.set_user(c)
        assert not channels.discover(tag,joined_only=1)["rows"]
        rows=channels.discover(tag,visibility="Public")["rows"]
        assert len(rows)==1 and rows[0]["name"]==public and rows[0]["visibility"]=="Public" and not rows[0]["joined"]
        assert not channels.discover(tag,visibility="Team restricted")["rows"]
        deny(lambda:channels.discover(tag,visibility="Private"),frappe.ValidationError)
        deny(lambda:channels.discover(tag,joined_only="yes"),frappe.ValidationError)
        channels.join(public)
        assert channels.discover(tag,joined_only=1)["rows"][0]["name"]==public
        print("member-only unread cursor, unread list, private channel exclusion, public/joined filters PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("Synthetic native capability rows rolled back PASS")
