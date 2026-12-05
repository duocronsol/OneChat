"""Synthetic ledger acceptance, disposable site only; no provider calls."""
import secrets
import frappe
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.collaboration import dm_sync as d, endpoint_registry as e, threads as t, activity, mirror_delivery as m
from onechat.inbox import visibility

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User")
    tables=(m.DOCTYPE,d.DOCTYPE,e.DOCTYPE,"OneChat Account",t.THREAD,t.MEMBER,t.ACTIVITY,"OneChat User","User")
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="mirror-ledger-"+secrets.token_hex(8)
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        account=insert("OneChat Account",tag,account_name=tag,status="Active",channel="WhatsApp",phone_id="111111111111111",business_id="333333333333333")
        for user,number in ((a,"+12025550101"),(b,"+12025550102")):
            frappe.set_user(user)
            e.request_registration(account,number,0,1)
            frappe.db.set_value(e.DOCTYPE,e.key(user,account),{"state":"Verified","proof_business_id":"333333333333333"})
        frappe.set_user(a)
        thread=t.get_or_create_dm(a,b)
        before=activity.post(thread,a,"Before consent",secrets.token_hex(16))["name"]
        assert not m.plan(thread,before,1)
        d.change(thread,"consent",0,account)
        frappe.set_user(b);d.change(thread,"consent",1,account)
        assert not m.plan(thread,before,1)
        frappe.set_user(a)
        msg=activity.post(thread,a,"After consent",secrets.token_hex(16))["name"]
        assert not m.plan(thread,msg,0)
        ids=m.plan(thread,msg,1)
        assert len(ids)==2 and m.plan(thread,msg,1)==ids
        assert not frappe.has_permission(m.DOCTYPE,"read",doc=ids[0])
        by_user={frappe.db.get_value(t.IDENTITY,frappe.db.get_value(m.DOCTYPE,i,"recipient"),"user"):i for i in ids}
        first,second=by_user[a],by_user[b]
        token=m.claim(first)
        assert token and not m.claim(first)
        assert not m.finish(first,"bad",outcome="Submitted",provider_id="wamid.fixture")
        assert m.finish(first,token,outcome="Submitted",provider_id="wamid.fixture")
        assert m.apply_receipt(account,"wamid.fixture","read")
        assert m.apply_receipt(account,"wamid.fixture","sent")
        assert frappe.db.get_value(m.DOCTYPE,first,"state")=="Read"
        assert not m.resolve_reply(account,"12025550102","wamid.fixture")
        assert not m.resolve_reply("other","12025550101","wamid.fixture")
        route=m.resolve_reply(account,"12025550101","wamid.fixture")
        assert route["thread"]==thread and route["reply_to"]==msg
        d.change(thread,"disable",2)
        assert not m.resolve_reply(account,"12025550101","wamid.fixture")
        assert not m.claim(second)
        assert frappe.db.get_value(m.DOCTYPE,second,"state")=="Cancelled"
        d.change(thread,"consent",3,account)
        frappe.set_user(b);d.change(thread,"consent",4,account)
        assert not m.plan(thread,msg,3)
        msg2=activity.post(thread,b,"New epoch",secrets.token_hex(16))["name"]
        fresh=m.plan(thread,msg2,3)
        assert len(fresh)==2
        claim=m.claim(fresh[0]);assert claim
        assert m.finish(fresh[0],claim,outcome="Unknown")
        assert not m.claim(fresh[0])
        assert not m.resolve_reply(account,"12025550101","wamid.fixture")
        print("forward-only planning, deduplication, claim, monotonic receipts, exact reply, revocation and unknown outcome PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("Synthetic mirror fixtures rolled back PASS")
