"""Synthetic pending registration only; no provider requests."""
import secrets
import frappe
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.collaboration import endpoint_registry as e
from onechat.inbox import visibility

def deny(fn,kind=frappe.PermissionError):
    try:fn()
    except kind:return
    raise AssertionError("Expected rejection")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert frappe.db.count("OneChat User")==0
    tag="endpoint-"+secrets.token_hex(8)
    tables=("OneChat Agent Endpoint","OneChat Account","OneChat User","User")
    counts={dt:frappe.db.count(dt) for dt in tables}
    try:
        fixture_agents()
        a,b=visibility.app_users()[:2]
        account=insert("OneChat Account",tag,account_name=tag,status="Active",channel="WhatsApp",phone_id="111111111111111")
        inactive=insert("OneChat Account",tag+"-inactive",account_name=tag+"-inactive",status="Inactive",channel="WhatsApp",phone_id="222222222222222")
        frappe.set_user(a)
        r=e.request_registration(account,"+12025550101",0,1,1,"parallel")
        assert r["revision"]==1 and r["number"]=="•••• 0101" and not r["verified"] and r["state"]=="Pending"
        assert not e.profile()["delivery_enabled"]
        deny(lambda:e.request_registration(account,"+12025550102",0),frappe.ValidationError)
        deny(lambda:e.request_registration(inactive,"+12025550102",0))
        assert not frappe.has_permission(e.DOCTYPE,"read",doc=e.key(a,account))
        frappe.set_user(b)
        row=next(r for r in e.profile()["rows"] if r["account"]==account)
        assert row["state"]=="Not registered" and row["number"]==""
        deny(lambda:e.revoke(account,1),frappe.ValidationError)
        frappe.set_user(a)
        r=e.revoke(account,1)
        assert r["state"]=="Revoked" and not r["message_requested"] and not r["call_requested"] and not r["number"]
        assert not frappe.db.get_value(e.DOCTYPE,e.key(a,account),"sender")
        print("self_registration_masking_revision_scope_inactive_account_and_revocation PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("synthetic_endpoint_rows_rolled_back PASS")
