"""Authorized rollback-only integration. No real push provider or RQ enqueue."""
import secrets
from unittest.mock import patch
import frappe
from frappe.utils import add_to_date, now_datetime
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization
from onechat.workspace import push_outbox as o, push_devices as d
from onechat.workspace.push_validation import encode
from onechat.workspace import push_policy, push_delivery

def execute():
    assert frappe.session.user == "Administrator"
    # Explicit user preference and quiet-time checks, with no real edits.
    from onechat.workspace import notifications
    from datetime import datetime
    with patch.object(push_policy,"can_use_app",return_value=True), patch.object(frappe.db,"get_value",return_value=1), patch.object(frappe.db,"exists",return_value=True), patch.object(notifications,"stored",return_value={"desktop":0}):
        assert push_policy.permitted("test-user","call") is False
    with patch.object(push_policy,"can_use_app",return_value=True), patch.object(frappe.db,"get_value",return_value=1), patch.object(frappe.db,"exists",return_value=True), patch.object(notifications,"stored",return_value={"quiet":1,"quiet_from":"21:00","quiet_to":"08:00"}), patch.object(push_policy,"now_datetime",return_value=datetime(2026,12,3,23,0)):
        assert push_policy.permitted("test-user","call") is False
    with patch.object(push_policy.accounts,"can_use",return_value=False):
        assert push_policy.shown("test-user","account","team") is False
    with patch.object(push_policy.accounts,"can_use",return_value=True), patch.object(frappe.db,"get_value",return_value="Active"), patch.object(frappe.defaults,"get_user_default",return_value='["account"]'):
        assert push_policy.shown("test-user","account","team") is False
    print("desktop_quiet_and_account_policy",True)
    base = frappe.db.count(o.DELIVERY)
    source = "synthetic-" + secrets.token_hex(12)
    endpoint = "https://fcm.googleapis.com/fcm/send/" + secrets.token_hex(16)
    sub = {"endpoint":endpoint,"keys":{"p256dh":encode(ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)), "auth":encode(secrets.token_bytes(16))}}
    try:
        device = d.enroll(sub,automatic_alerts=1)["id"]
        until = add_to_date(now_datetime(),seconds=45)
        epoch = "synthetic-epoch"
        key = o.delivery_id("call",source,epoch,device)
        # Only synthetic device is eligible; do not create rows for real agents.
        original_get_all = frappe.get_all
        def rows(doctype,*args,**kwargs):
            if doctype==o.DEVICE:
                return [frappe._dict(name=device,user="Administrator")]
            return original_get_all(doctype,*args,**kwargs)
        with patch.object(o,"event_window",return_value=(epoch,until)), patch.object(push_policy,"eligible",return_value=True), patch.object(frappe,"get_all",side_effect=rows), patch.object(frappe,"enqueue") as enqueue, patch.object(frappe.db,"commit"), patch.object(push_delivery,"send",return_value="accepted") as send:
            o.fanout("call",source)
            o.fanout("call",source)
            assert frappe.db.count(o.DELIVERY,{"source_name":source})==1
            assert enqueue.call_count==1
            assert enqueue.call_args.kwargs["enqueue_after_commit"] is True
            o.deliver(key)
            assert frappe.db.get_value(o.DELIVERY,key,"state")=="Accepted"
            send.assert_called_once()
            assert send.call_args.args[1]=="call"
            assert 1 <= send.call_args.args[2] <= 45
            print("dedupe_claim_and_bounded_ttl",True)
        # Revocation before send must prevent provider contact.
        other = source+"-revoked"
        other_key = o.delivery_id("message",other,epoch,device)
        with patch.object(o,"event_window",return_value=(epoch,until)), patch.object(push_policy,"eligible",return_value=True), patch.object(frappe,"get_all",side_effect=rows), patch.object(frappe,"enqueue"), patch.object(frappe.db,"commit"), patch.object(push_delivery,"send") as send:
            o.fanout("message",other)
            assert d.revoke(device)["revoked"]
            o.deliver(other_key)
            assert frappe.db.get_value(o.DELIVERY,other_key,"state")=="Skipped"
            send.assert_not_called()
            print("revoked_device_suppression",True)
    finally:
        frappe.db.rollback()
    assert frappe.db.count(o.DELIVERY)==base
    print("synthetic_delivery_rows_rolled_back",True)
