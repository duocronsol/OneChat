"""Committed-claim acceptance test, exclusively on a disposable database."""
import json,secrets
from unittest.mock import patch
import frappe
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.inbox import visibility
from onechat.collaboration import activity,dm_sync as d,endpoint_registry as e,threads as t
from onechat.collaboration import mirror_delivery as m,mirror_worker as w,mirror_release as r,mirror_window as windows,communication_policy as p

def run():
    assert frappe.local.site==SITE and frappe.conf.db_name=="onechat_release_acceptance_dec21"
    assert frappe.session.user=="Administrator"
    previous=set(visibility.app_users())
    fixture_agents()
    a,b,_=sorted(set(visibility.app_users())-previous)
    tag="release-test-"+secrets.token_hex(8)
    account=insert("OneChat Account",tag,account_name=tag,status="Active",channel="WhatsApp",phone_id=str(100000000000000+secrets.randbelow(900000000000000)),business_id="333333333333333",url="https://graph.facebook.com",version="v23.0")
    for user,number in ((a,"+12025550101"),(b,"+12025550102")):
        frappe.set_user(user)
        e.request_registration(account,number,0,1)
        frappe.db.set_value(e.DOCTYPE,e.key(user,account),{"state":"Verified","proof_business_id":"333333333333333"})
    frappe.set_user("Administrator")
    policy=dict(p.DEFAULT,mirror_requested=True,mirror_accounts=[account])
    revision=p.read()[1]+1
    p.save(policy,revision-1)
    config={"onechat_mirror_delivery_enabled":0,"onechat_mirror_approved_accounts":[account],"onechat_mirror_release":{account:{"not_before":now_datetime().strftime("%Y-%m-%d %H:%M:%S"),"policy_revision":revision}}}
    with patch.object(r,"config",return_value=config),patch.object(w,"queue"),patch.object(windows,"open_window",return_value=True),patch("requests.post",side_effect=AssertionError("network prohibited")),patch.object(w,"send",return_value=("Submitted","wamid.synthetic.release")) as send:
        frappe.set_user(a);thread=t.get_or_create_dm(a,b);d.change(thread,"consent",0,account)
        frappe.set_user(b);d.change(thread,"consent",1,account)
        frappe.set_user(a)
        old=activity.post(thread,a,"Old",secrets.token_hex(16))["name"]
        assert not frappe.db.count(m.DOCTYPE,{"activity":old})
        frappe.db.set_value(d.DOCTYPE,thread,"modified",add_to_date(now_datetime(),seconds=-10),update_modified=False)
        config["onechat_mirror_delivery_enabled"]=1
        assert r.boundary(account)
        assert d.options(thread)["sync"]["state"]=="renewal_required"
        stale=activity.post(thread,a,"Old consent",secrets.token_hex(16))["name"]
        assert not frappe.db.count(m.DOCTYPE,{"activity":stale})
        d.change(thread,"disable",2);d.change(thread,"consent",3,account)
        frappe.set_user(b);d.change(thread,"consent",4,account)
        assert d.options(thread)["sync"]["delivery_enabled"]
        frappe.set_user(a)
        msg=activity.post(thread,a,"Fresh consent",secrets.token_hex(16))["name"]
        rows=frappe.get_all(m.DOCTYPE,filters={"activity":msg},pluck="name")
        assert len(rows)==2
        frappe.set_user("Administrator");frappe.db.commit()
        assert w.dispatch(rows[0])=="Submitted"
        assert frappe.db.get_value(m.DOCTYPE,rows[0],"state")=="Submitted"
        assert w.dispatch(rows[0])=="not_planned"
        assert send.call_count==1
        original=w.users_for
        revoked=False
        def revoke_after_claim(name):
            nonlocal revoked
            users=original(name)
            if not revoked:
                revoked=True
                frappe.set_user(a)
                d.change(thread,"disable",5)
                frappe.db.commit()
                frappe.set_user("Administrator")
            return users
        with patch.object(w,"users_for",side_effect=revoke_after_claim):
            assert w.dispatch(rows[1]) in ("cancelled","consent_changed")
        assert send.call_count==1
        assert frappe.db.get_value(m.DOCTYPE,rows[1],"state")=="Cancelled"
        assert not d.projection(frappe.get_doc(t.THREAD,thread),None)["delivery_enabled"]
        config["onechat_mirror_delivery_enabled"]=0
        assert not r.boundary(account)
        frappe.db.commit()
    print("Fresh consent, no history replay, durable claim, duplicate dispatch, revocation before submit: PASS")
