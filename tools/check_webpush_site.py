"""Run only from an authorized bench console after schema sync.

Creates synthetic subscriptions inside a transaction that is rolled back.
No real push requests, no output of key material or endpoint IDs.
"""
import json
import secrets
from unittest.mock import patch

import frappe
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from onechat.workspace import push_devices as d, push_identity as i, push_delivery as delivery
from onechat.workspace.push_validation import encode, endpoint_id
from onechat.workspace.session import can_use_app


def execute():
    assert frappe.session.user == "Administrator"
    assert i.published()
    key = i.published()
    assert i.ensure() and i.published() == key
    assert i.public_key(i.signing_key().private_key) == key
    print("site_identity_stable_and_valid", True)
    original_count = frappe.db.count(d.DOCTYPE)
    fake = {
        "endpoint": "https://fcm.googleapis.com/fcm/send/" + secrets.token_hex(16),
        "keys": {
            "p256dh": encode(ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
                serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)),
            "auth": encode(secrets.token_bytes(16)),
        },
    }
    fake_id = endpoint_id(fake["endpoint"])
    try:
        first = d.enroll(json.dumps(fake))
        assert first["id"] == fake_id
        assert d.enroll(fake)["id"] == fake_id
        assert frappe.db.count(d.DOCTYPE) == original_count + 1
        assert d.subscription_for(fake_id) == fake
        stored = frappe.db.get_value(d.DOCTYPE, fake_id, "encrypted_subscription")
        assert fake["endpoint"] not in stored and fake["keys"]["auth"] not in stored
        assert any(row["id"] == fake_id for row in d.devices())
        print("encrypted_storage_and_idempotent_enrollment", True)
        users = frappe.get_all("OneChat User", filters={"enabled":1}, pluck="user", limit_page_length=20)
        user = next((u for u in users if u != "Administrator" and can_use_app(u)), None)
        if user:
            frappe.set_user(user)
            assert not frappe.has_permission(d.DOCTYPE, "read", doc=fake_id)
            assert d.subscription_for(fake_id) is None
            assert not d.revoke(fake_id)["revoked"]
            assert all(row["id"] != fake_id for row in d.devices())
            try:
                d.enroll(fake)
            except frappe.ValidationError:
                pass
            else:
                raise AssertionError("Cross-user enrollment not blocked")
            print("cross_user_isolation", True)
        else:
            print("cross_user_isolation", "no eligible second user")
        frappe.set_user("Administrator")
        # Exercise real Web Push encryption and signing with the HTTP boundary
        # mocked. This proves payload construction, not provider delivery.
        response = requests.Response()
        response.status_code = 201
        response._content = b""
        with patch("frappe.utils.get_url", return_value="https://example.com"), patch.object(
                requests.Session, "request", return_value=response) as http:
            assert delivery.send_test(fake) == "accepted"
            http.assert_called_once()
            args = http.call_args
            assert args.args[0].upper() == "POST"
            assert args.kwargs["allow_redirects"] is False
            assert args.kwargs["timeout"] == (4, 6)
            assert args.kwargs["data"] and b"Background notification" not in args.kwargs["data"]
        print("encrypted_test_delivery_mocked_transport", True)
        assert d.revoke(fake_id)["revoked"]
        assert not d.revoke(fake_id)["revoked"]
        print("owner_revocation", True)
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert frappe.db.count(d.DOCTYPE) == original_count
    print("synthetic_records_rolled_back", True)
