"""Site-scoped VAPID identity, created only by installation/migration."""
import frappe
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from frappe.utils.password import decrypt, encrypt
from onechat.workspace.push_validation import encode

DOCTYPE = "OneChat Push Identity"
NAME = "site"


def public_key(private):
    return encode(private.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))


def ensure():
    if not frappe.db.table_exists(DOCTYPE):
        return False
    if frappe.db.exists(DOCTYPE, NAME):
        return True
    private = ec.generate_private_key(ec.SECP256R1())
    raw = encode(private.private_numbers().private_value.to_bytes(32, "big"))
    frappe.db.savepoint("onechat_push_identity")
    try:
        frappe.get_doc({"doctype": DOCTYPE, "key_id": NAME,
            "public_key": public_key(private),
            "encrypted_private_key": encrypt(raw)}).insert(ignore_permissions=True)
    except frappe.DuplicateEntryError:
        frappe.db.rollback(save_point="onechat_push_identity")
        return bool(frappe.db.exists(DOCTYPE, NAME))
    return True


def published():
    if not frappe.db.table_exists(DOCTYPE):
        return None
    return frappe.db.get_value(DOCTYPE, NAME, "public_key")


def signing_key():
    from py_vapid import Vapid02
    row = frappe.db.get_value(DOCTYPE, NAME,
        ["public_key", "encrypted_private_key"], as_dict=True)
    if not row:
        raise ValueError("Push identity not provisioned")
    key = Vapid02.from_raw(decrypt(row.encrypted_private_key).encode('ascii'))
    if public_key(key.private_key) != row.public_key:
        raise ValueError("Push identity mismatch")
    return key
