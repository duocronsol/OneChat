"""Disposable site ownership verification lifecycle. No provider traffic."""
import secrets
from unittest.mock import patch
import frappe
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.collaboration import endpoint_registry as e,endpoint_proof as p
from onechat.inbox import visibility

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert frappe.db.count("OneChat User")==0
    counts={dt:frappe.db.count(dt) for dt in ("OneChat Agent Endpoint","OneChat Account","OneChat User","User","OneChat Message")}
    tag="proof-"+secrets.token_hex(8)
    try:
        fixture_agents()
        a,b=visibility.app_users()[:2]
        account=insert("OneChat Account",tag,account_name=tag,status="Active",channel="WhatsApp",phone_id="111111111111111",business_id="333333333333333",display_phone_number="+12025550199")
        cls=type(frappe.get_doc(e.ACCOUNT,account))
        with patch.object(cls,"get_password",return_value="test-fixture-only"):
            frappe.set_user(a)
            e.request_registration(account,"+12025550101",0,1,1,"parallel")
            proof=p.begin(account,1)
            assert proof["number"]=="12025550199" and not proof["registration"]["verified"]
            def send(body=proof["message"],sender="12025550101",business="333333333333333",authenticated=True):
                msg={"type":"text","from":sender,"text":{"body":body}}
                assert p.is_control(msg)
                with patch.object(p,"verify_account_signature",return_value=authenticated):
                    return p.consume(msg,"111111111111111",business,b"fixture","fixture")
            assert not send(authenticated=False)
            assert not send(sender="12025550102")
            assert not send(business="999999999999999")
            assert send()
            assert not send()
            row=next(r for r in e.profile()["rows"] if r["account"]==account)
            assert row["verified"] and row["state"]=="Verified" and row["revision"]==3 and row["number"]=="•••• 0101"
            assert not frappe.db.get_value(e.DOCTYPE,e.key(a,account),"challenge_lookup")
            frappe.set_user(b)
            e.request_registration(account,"+12025550101",0)
            other=p.begin(account,1)
            assert not send(body=other["message"])
            frappe.set_user(a)
            assert not e.revoke(account,3)["verified"]
            assert not send()
            frappe.set_user(b)
            assert send(body=other["message"])
            assert not e.profile()["delivery_enabled"]
            print("account_sender_bound_proof_single_use_and_unique_ownership PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("all_synthetic_proof_rows_rolled_back PASS")
