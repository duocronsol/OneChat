"""Rollback-only identity review integration on the disposable site."""
import secrets
import frappe
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.collaboration.identity_review import preview
from onechat.inbox import visibility

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert frappe.db.count("OneChat User")==0
    tables=("OneChat Contact","OneChat Contact Link","OneChat User","User","OneChat Message")
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="identity-review-"+secrets.token_hex(8)
    try:
        fixture_agents()
        a,b=visibility.app_users()[:2]
        name=insert("OneChat Contact",tag,contact_name="Synthetic",channel="WhatsApp",disable=0,email=a,assigned_to=a)
        assert preview(name)=={"state":"unclassified","candidates":[],"verified":False}
        frappe.db.set_value("OneChat Contact",name,{"reference_doctype":"User","reference_docname":a})
        assert preview(name)=={"state":"candidate","candidates":[{"user":a,"evidence":["linked_user"]}],"verified":False}
        insert("OneChat Contact Link",tag+"-link",parent=name,parenttype="OneChat Contact",parentfield="links",idx=1,link_doctype="User",link_name=b)
        assert preview(name)["state"]=="conflict"
        frappe.set_user(a)
        try:preview(name)
        except frappe.PermissionError:pass
        else:raise AssertionError("Nonadmin review was allowed")
        print("unverified_email_ignored_explicit_link_candidate_conflict_admin_only PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("synthetic_identity_review_rows_rolled_back PASS")
