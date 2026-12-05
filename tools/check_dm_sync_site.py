"""Disposable DB only. Synthetic verified endpoint fixtures, no provider delivery."""
import secrets
from unittest.mock import patch
import frappe
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.collaboration import dm_sync as d, endpoint_registry as e, threads as t, api
from onechat.inbox import visibility

def deny(fn,kind=frappe.PermissionError):
    try:fn()
    except kind:return
    raise AssertionError("Expected rejection")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User")
    tables=(d.DOCTYPE,e.DOCTYPE,"OneChat Account",t.THREAD,t.MEMBER,t.ACTIVITY,"OneChat User","User")
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="dm-consent-"+secrets.token_hex(8)
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        account=insert("OneChat Account",tag,account_name=tag,status="Active",channel="WhatsApp",phone_id="111111111111111",business_id="333333333333333")
        for user,number in ((a,"+12025550101"),(b,"+12025550102")):
            frappe.set_user(user)
            e.request_registration(account,number,0,1)
            # Explicit disposable fixture only. Production proof is not bypassed.
            frappe.db.set_value(e.DOCTYPE,e.key(user,account),{"state":"Verified","proof_business_id":"333333333333333"})
        frappe.set_user(a)
        thread=t.get_or_create_dm(a,b)
        assert d.options(thread)["accounts"]==[account]
        assert d.options(thread)["sync"]["state"]=="off"
        r=d.change(thread,"consent",0,account)
        assert r["state"]=="requested" and r["self_consented"] and not r["delivery_enabled"]
        assert d.change(thread,"consent",1,account)==r
        deny(lambda:d.change(thread,"disable",0),frappe.ValidationError)
        frappe.set_user(c)
        deny(lambda:d.options(thread));deny(lambda:d.change(thread,"disable",1))
        frappe.set_user(b)
        r=d.change(thread,"consent",1,account)
        assert r["state"]=="consented" and not r["delivery_enabled"]
        assert r["self_consented"] and r["peer_consented"]
        boundary=frappe.db.get_value(d.DOCTYPE,thread,"boundary")
        assert boundary==frappe.db.get_value(t.THREAD,thread,"activity_seq")
        rows=api.timeline(thread)["rows"]
        assert [r["kind"] for r in rows[-2:]]==["Sync requested","Sync consented"]
        assert not any("+1202555" in str(r) for r in rows)
        r=d.change(thread,"disable",2)
        assert r["state"]=="off" and r["epoch"]==2
        frappe.set_user(a)
        r=d.change(thread,"consent",3,account)
        assert r["epoch"]==3 and r["state"]=="requested"
        frappe.set_user(b)
        e.revoke(account,1)
        assert d.options(thread)["sync"]["state"]=="stale"
        frappe.set_user(a)
        assert d.options(thread)["sync"]["state"]=="stale"
        deny(lambda:d.change(thread,"consent",4,account),frappe.ValidationError)
        assert d.change(thread,"disable",4)["state"]=="off"
        assert not frappe.has_permission(d.DOCTYPE,"read",doc=thread)
        print("DM membership privacy, two-party consent, revision, timeline, epoch, endpoint revocation PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("Synthetic consent fixtures rolled back PASS")
