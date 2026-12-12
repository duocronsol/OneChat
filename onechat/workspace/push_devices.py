"""Explicit, owner-scoped per-device opt-in. No customer content or sends."""

import json
import re

import frappe
from frappe.utils import add_days, now_datetime
from frappe.utils.password import decrypt, encrypt

from onechat.workspace import push_identity
from onechat.workspace.push_validation import endpoint_id, validate
from onechat.workspace.session import require_app_user

DOCTYPE = "OneChat Push Device"
MAX_DEVICES = 8
LEASE_DAYS = 30
ID = re.compile(r"[a-f0-9]{64}\Z")


def guard():
	require_app_user()
	if not frappe.db.table_exists(DOCTYPE):
		frappe.throw("Web Push schema is not ready.")


def own_row(device_id, lock=False):
	if not isinstance(device_id, str) or not ID.fullmatch(device_id):
		frappe.throw("Invalid push device.")
	filters = {"name": device_id, "user": frappe.session.user}
	if frappe.db.has_column(DOCTYPE, "transport"):
		filters["transport"] = ["!=", "Expo"]
	return frappe.db.get_value(
		DOCTYPE,
		filters,
		["name", "user", "expires_at", "encrypted_subscription"],
		as_dict=True,
		for_update=lock,
	)


@frappe.whitelist(methods=["GET", "POST"])
def configuration():
	guard()
	key = push_identity.published()
	return {
		"public_key": key,
		"ready": bool(key),
		"lease_days": LEASE_DAYS,
		"automatic_alerts": frappe.db.table_exists("OneChat Push Delivery"),
	}


@frappe.whitelist(methods=["POST"])
def enroll(subscription, automatic_alerts=0):
	guard()
	if not push_identity.published():
		frappe.throw("Web Push identity is not ready.")
	try:
		device_id, info = validate(frappe.parse_json(subscription))
	except (ValueError, TypeError):
		frappe.throw("Unsupported or invalid browser push subscription.")
	user = frappe.session.user
	# Serialize cap checks per user; the endpoint digest is globally unique on
	# this site. Never transfer an existing endpoint to another account.
	frappe.db.get_value("User", user, "name", for_update=True)
	previous = frappe.db.get_value(DOCTYPE, device_id, "user", for_update=True)
	if previous and previous != user:
		frappe.throw("This browser subscription belongs to another account. Revoke it before enrolling.")
	expires = add_days(now_datetime(), LEASE_DAYS)
	values = {
		"encrypted_subscription": encrypt(json.dumps(info)),
		"expires_at": expires,
		"automatic_alerts": int(str(automatic_alerts) in ("1", "True", "true")),
	}
	if previous:
		frappe.db.set_value(DOCTYPE, device_id, values)
	else:
		if frappe.db.count(DOCTYPE, {"user": user}) >= MAX_DEVICES:
			frappe.throw("Device limit reached. Revoke an old device first.")
		frappe.get_doc({"doctype": DOCTYPE, "subscription_id": device_id, "user": user, **values}).insert(
			ignore_permissions=True
		)
	return {"id": device_id, "expires_at": str(expires)}


@frappe.whitelist(methods=["GET", "POST"])
def devices():
	guard()
	return [
		{"id": row.name, "expires_at": str(row.expires_at), "automatic_alerts": bool(row.automatic_alerts)}
		for row in frappe.get_all(
			DOCTYPE,
			filters={"user": frappe.session.user},
			fields=["name", "expires_at", "automatic_alerts"],
			order_by="creation asc",
			limit_page_length=MAX_DEVICES,
		)
	]


@frappe.whitelist(methods=["POST"])
def revoke(device_id):
	guard()
	if not isinstance(device_id, str) or not ID.fullmatch(device_id):
		frappe.throw("Invalid push device.")
	row = frappe.db.get_value(
		DOCTYPE, {"name": device_id, "user": frappe.session.user}, ["name"], as_dict=True, for_update=True
	)
	if row:
		frappe.db.delete(DOCTYPE, {"name": row.name, "user": frappe.session.user})
	return {"revoked": bool(row)}


def subscription_for(device_id):
	row = own_row(device_id)
	if not row or row.expires_at <= now_datetime():
		return None
	key, subscription = validate(json.loads(decrypt(row.encrypted_subscription)))
	if key != device_id:
		raise ValueError("Push subscription identity mismatch")
	return subscription
