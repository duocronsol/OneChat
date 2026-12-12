"""OneChat native message notifications, opt-in and first-party beta only."""

import ast
import hashlib
import json
import re
from datetime import datetime, timezone

import frappe
import requests
from frappe import sessions
from frappe.utils import add_to_date, now_datetime, time_diff_in_seconds
from frappe.utils.password import decrypt, encrypt

from onechat.workspace import push_devices

EXPO_SEND = "https://exp.host/--/api/v2/push/send"
TOKEN = re.compile(r"(?:Expo|Exponent)PushToken\[[A-Za-z0-9_-]{10,128}\]\Z")
LEASE_HOURS = 24


def valid_token(token):
	return isinstance(token, str) and bool(TOKEN.fullmatch(token))


def device_id(token):
	return hashlib.sha256(("onechat:expo:v1:" + token).encode()).hexdigest()


def ready():
	return bool(
		frappe.conf.get("onechat_native_message_push") is True
		and frappe.conf.get("onechat_expo_push_access_token")
		and frappe.db.table_exists("OneChat Push Delivery")
		and frappe.db.has_column(push_devices.DOCTYPE, "transport")
	)


def session_id():
	sid = frappe.session.sid
	# A live cookie session is required, not an API key or OAuth bearer.
	if not sid or sid == "Guest" or frappe.request.cookies.get("sid") != sid:
		return None
	return getattr(sessions, "hash_sid", lambda value: value)(sid)


def session_details(raw):
	if not isinstance(raw, str) or len(raw) > 16384:
		return None
	try:
		return json.loads(raw)
	except ValueError:
		# Older supported Frappe builds persist the session dict as a
		# Python literal. Never evaluate it as general Python code.
		return ast.literal_eval(raw)


def live_session(user, stored_sid):
	if not isinstance(stored_sid, str) or not stored_sid or stored_sid == "Guest":
		return False
	record = frappe.db.get_value(
		"Sessions",
		{
			"sid": stored_sid,
			"user": user,
			"status": "Active",
			"lastupdate": [">", sessions.get_expired_threshold()],
		},
		["sessiondata", "lastupdate"],
		order_by="lastupdate desc",
		as_dict=True,
	)
	if not record:
		return False
	try:
		details = session_details(record.sessiondata or "{}")
		if not isinstance(details, dict) or details.get("audit_user") or details.get("impersonated_by"):
			return False
		if details.get("session_expiry") and time_diff_in_seconds(
			now_datetime(), record.lastupdate
		) > sessions.get_expiry_in_seconds(details["session_expiry"]):
			return False
		until = details.get("session_end")
		if not until:
			return True
		end = datetime.fromisoformat(until)
		return end.tzinfo is not None and end > datetime.now(timezone.utc)
	except (TypeError, ValueError, SyntaxError, RecursionError):
		return False


@frappe.whitelist(methods=["POST"])
def enroll(token):
	push_devices.guard()
	user = frappe.session.user
	sid = session_id()
	if not ready() or not live_session(user, sid):
		frappe.throw("Native message alerts are not available for this session.", frappe.PermissionError)
	if not valid_token(token):
		frappe.throw("Invalid native notification token.")
	key = device_id(token)
	dt = push_devices.DOCTYPE
	frappe.db.get_value("User", user, "name", for_update=True)
	old = frappe.db.get_value(dt, key, ["user", "transport"], as_dict=True, for_update=True)
	if old and (old.user != user or old.transport != "Expo"):
		frappe.throw("Revoke the existing enrollment before changing accounts.", frappe.PermissionError)
	expires = add_to_date(now_datetime(), hours=LEASE_HOURS)
	fields = {
		"transport": "Expo",
		"encrypted_subscription": encrypt(json.dumps({"token": token, "session": sid})),
		"automatic_alerts": 1,
		"expires_at": expires,
	}
	if old:
		frappe.db.set_value(dt, key, fields)
	else:
		if frappe.db.count(dt, {"user": user}) >= push_devices.MAX_DEVICES:
			frappe.throw("Device limit reached. Revoke an old device first.")
		frappe.get_doc({"doctype": dt, "subscription_id": key, "user": user, **fields}).insert(
			ignore_permissions=True
		)
	return {"id": key, "expires_at": str(expires)}


@frappe.whitelist(methods=["POST"])
def revoke(token):
	push_devices.guard()
	if not frappe.db.has_column(push_devices.DOCTYPE, "transport") or not valid_token(token):
		return {"revoked": False}
	name = device_id(token)
	filters = {"name": name, "user": frappe.session.user, "transport": "Expo"}
	row = frappe.db.get_value(push_devices.DOCTYPE, filters, "name", for_update=True)
	if row:
		frappe.db.delete(push_devices.DOCTYPE, filters)
	return {"revoked": bool(row)}


def deliver(name, device, kind, ttl):
	if kind not in ("message", "internal_message") or not 1 <= ttl <= 300 or not ready():
		return "not_ready"
	payload = json.loads(decrypt(device.encrypted_subscription))
	token = payload.get("token")
	if (
		not valid_token(token)
		or device_id(token) != name
		or not live_session(device.user, payload.get("session"))
	):
		return "not_ready"
	# Fixed notification data only. Never put customer, contact, workspace,
	# agent, URL or source IDs in the provider request.
	with requests.Session() as client:
		client.trust_env = False
		response = client.post(
			EXPO_SEND,
			headers={"Authorization": "Bearer " + frappe.conf["onechat_expo_push_access_token"]},
			json={
				"to": token,
				"title": "OneChat",
				"body": "You have a new message.",
				"channelId": "onechat-messages",
				"sound": "default",
				"ttl": ttl,
				"data": {"version": 1, "kind": "message"},
			},
			allow_redirects=False,
			timeout=(4, 6),
		)
	if response.status_code != 200:
		return "failed"
	ticket = response.json().get("data") or {}
	if ticket.get("status") == "ok":
		return "accepted"
	return "expired" if (ticket.get("details") or {}).get("error") == "DeviceNotRegistered" else "failed"
