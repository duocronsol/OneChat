"""Disposable database only; no provider traffic and no real users."""
import secrets
import frappe
from frappe.utils import add_to_date,now_datetime
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.collaboration import communication_policy as p,mirror_quota as q,mirror_delivery as m,mirror_diagnostics as h,dm_sync as d,endpoint_registry as e,threads as t,activity,native_quick_replies as replies
from onechat.inbox import visibility

def deny(fn,kind=frappe.PermissionError):
    try:fn()
    except kind:return
    raise AssertionError("Expected rejection")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User")
    tables=(p.DOCTYPE,q.DOCTYPE,m.DOCTYPE,d.DOCTYPE,e.DOCTYPE,"OneChat Account",t.THREAD,t.MEMBER,t.ACTIVITY,"OneChat User","User","OneChat Quick Reply")
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="mirror-reliability-"+secrets.token_hex(8)
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        account=insert("OneChat Account",tag,account_name=tag,status="Active",channel="WhatsApp",phone_id="111111111111111",business_id="333333333333333")
        value={**p.DEFAULT,"mirror_requested":True,"mirror_accounts":[account],"daily_limit":1,"handoff_requested":True,"default_mode":"system_first","allow_override":True}
        initial=p.get()
        assert not initial["mirror_active"] and not initial["handoff_active"]
        saved=p.save(value,initial["revision"])
        assert saved["revision"]==initial["revision"]+1 and saved["policy"]==value
        deny(lambda:p.save(value,initial["revision"]),frappe.ValidationError)
        for user,number in ((a,"+12025550101"),(b,"+12025550102")):
            frappe.set_user(user)
            e.request_registration(account,number,0,1,1,"parallel")
            frappe.db.set_value(e.DOCTYPE,e.key(user,account),{"state":"Verified","proof_business_id":"333333333333333"})
        frappe.set_user(a)
        deny(p.get);deny(lambda:p.save(value,saved["revision"]));deny(h.status);deny(lambda:h.recover(account))
        thread=t.get_or_create_dm(a,b)
        d.change(thread,"consent",0,account)
        frappe.set_user(b);d.change(thread,"consent",1,account)
        frappe.set_user(a)
        msg=activity.post(thread,a,"After consent",secrets.token_hex(16))["name"]
        names=m.plan(thread,msg,1)
        assert len(names)==2
        ids={frappe.db.get_value(t.IDENTITY,frappe.db.get_value(m.DOCTYPE,i,"recipient"),"user"):i for i in names}
        first,second=ids[a],ids[b]
        assert q.reserve(account,first)
        assert not q.reserve(account,first)
        assert not q.reserve(account,second)
        token=m.claim(first);assert token
        opaque=m.bind_callback(first,token,"12025550101")
        assert opaque
        event={"biz_opaque_callback_data":opaque,"recipient_id":"12025550102","id":"wamid.early","status":"read"}
        assert m.callback_receipt(account,event)
        assert frappe.db.get_value(m.DOCTYPE,first,"state")=="Sending"
        event["recipient_id"]="12025550101"
        assert m.callback_receipt("wrong-account",event)
        assert frappe.db.get_value(m.DOCTYPE,first,"state")=="Sending"
        assert m.callback_receipt(account,event)
        assert frappe.db.get_value(m.DOCTYPE,first,"state")=="Read"
        assert m.finish(first,token,outcome="Submitted",provider_id="wamid.early")
        assert not m.finish(first,token,outcome="Submitted",provider_id="wamid.other")
        assert m.callback_receipt(account,dict(event,status="sent"))
        assert frappe.db.get_value(m.DOCTYPE,first,"state")=="Read"
        d.change(thread,"disable",2)
        assert frappe.db.get_value(m.DOCTYPE,second,"state")=="Cancelled"
        # Isolate claim recovery from dispatch: never resend.
        d.change(thread,"consent",3,account)
        frappe.set_user(b);d.change(thread,"consent",4,account)
        frappe.set_user(a)
        msg2=activity.post(thread,a,"New epoch",secrets.token_hex(16))["name"]
        fresh=m.plan(thread,msg2,3)
        claim=m.claim(fresh[0]);assert claim
        user=frappe.db.get_value(t.IDENTITY,frappe.db.get_value(m.DOCTYPE,fresh[0],"recipient"),"user")
        sender="12025550101" if user==a else "12025550102"
        cb=m.bind_callback(fresh[0],claim,sender)
        assert not m.recover_abandoned(fresh[0])
        frappe.db.set_value(m.DOCTYPE,fresh[0],"claimed_at",add_to_date(now_datetime(),minutes=-11))
        frappe.set_user("Administrator")
        assert h.recover(account)["recovered"]==1
        assert frappe.db.get_value(m.DOCTYPE,fresh[0],"state")=="Unknown"
        assert not m.claim(fresh[0])
        assert m.callback_receipt(account,{"biz_opaque_callback_data":cb,"recipient_id":sender,"id":"wamid.late","status":"delivered"})
        assert frappe.db.get_value(m.DOCTYPE,fresh[0],"state")=="Delivered"
        summary=next(r for r in h.status()["rows"] if r["account"]==account)
        assert summary["reserved"]==1 and summary["daily_limit"]==1
        frappe.set_user(a)
        old=e.profile()["rows"][0]
        assert old["calling_readiness"]["requested_mode"]=="parallel"
        assert old["calling_readiness"]["effective_mode"]=="system_only"
        result=e.save_preferences(account,old["revision"],1,1,"system_first")
        assert result["verified"] and result["revision"]==old["revision"]+1
        assert d.options(thread)["sync"]["state"]=="stale"
        # Native quick replies follow real conversation access; attachment excluded.
        insert("OneChat Quick Reply",tag+"-text",shortcut=tag,title="Test",message="Hello {{name}}")
        insert("OneChat Quick Reply",tag+"-file",shortcut=tag+"-file",title="Attachment",message="Hello",attach="/private/files/fixture")
        assert [r.name for r in replies.search(thread,tag)]==[tag+"-text"]
        frappe.set_user(c);deny(lambda:replies.search(thread,tag))
        print("admin policy, quota, early/late signed receipt correlation, recovery, consent invalidation, native quick reply access PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("Synthetic reliability fixtures rolled back PASS")
