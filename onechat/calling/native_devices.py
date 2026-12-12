"""Server-side native call wake identity. No push send, login, claim or media."""

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, now_datetime
from frappe.utils.password import decrypt, encrypt
from werkzeug.wrappers import Response

from onechat.calling import direct_agent, ledger, native_offers, reservations
from onechat.calling import native_device_policy as policy
from onechat.calling.native_offer_policy import valid_id
from onechat.workspace import native_message_push
from onechat.workspace.session import require_app_user

DOCTYPE = "OneChat Native Call Device"
MAX_DEVICES = 4
LEASE_HOURS = 8


def ready():
	return bool(
		frappe.conf.get("onechat_native_wake_auth_pilot") is True
		and frappe.conf.get("onechat_native_offer_pilot") is True
		and frappe.db.table_exists(DOCTYPE)
	)


def unavailable():
	frappe.throw(_("Native call device is unavailable."), frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
def enroll(device_id: str, platform: str):
	require_app_user()
	user = frappe.session.user
	key = policy.device_key(device_id)
	if not ready() or not key or platform not in ("iOS", "Android") or not direct_agent.registered(user):
		unavailable()
	sid = native_message_push.session_id()
	if not native_message_push.live_session(user, sid):
		unavailable()
	reservations.lock_user(user)
	previous = frappe.db.get_value(DOCTYPE, key, ["user", "expires_at"], as_dict=True, for_update=True)
	now = now_datetime()
	if previous and previous.user != user:
		if previous.expires_at > now:
			unavailable()
		frappe.db.delete(DOCTYPE, {"name": key, "expires_at": ["<=", now]})
		previous = None
	if not previous:
		frappe.db.delete(DOCTYPE, {"user": user, "expires_at": ["<=", now]})
	if not previous and frappe.db.count(DOCTYPE, {"user": user, "expires_at": [">", now]}) >= MAX_DEVICES:
		unavailable()
	secret = policy.issue(device_id)
	expires = add_to_date(now, hours=LEASE_HOURS)
	values = {
		"platform": platform,
		"secret_digest": policy.digest(secret),
		"session_ref": encrypt(sid),
		"expires_at": expires,
	}
	if previous:
		frappe.db.set_value(DOCTYPE, key, values)
	else:
		frappe.get_doc({"doctype": DOCTYPE, "device_key": key, "user": user, **values}).insert(
			ignore_permissions=True
		)
	return {"credential": secret, "expires_at": str(expires)}


@frappe.whitelist(methods=["POST"])
def revoke(device_id: str):
	require_app_user()
	key = policy.device_key(device_id)
	if key and frappe.db.table_exists(DOCTYPE):
		# Logout or opting out must work after the feature flag is disabled.
		frappe.db.delete(DOCTYPE, {"name": key, "user": frappe.session.user})
	return {"ok": True}


def authentic_user(credential):
	key = policy.parse(credential)
	if not key or not ready():
		return None
	row = frappe.db.get_value(
		DOCTYPE, key, ["secret_digest", "user", "expires_at", "session_ref"], as_dict=True
	)
	if not row or row.expires_at <= now_datetime() or not policy.matching(credential, row.secret_digest):
		return None
	if not direct_agent.registered(row.user):
		return None
	try:
		sid = decrypt(row.session_ref)
	except Exception:
		return None
	return row.user if native_message_push.live_session(row.user, sid) else None


def response(ring=False, seconds=0):
	# A real Werkzeug response prevents an authentication result from being
	# reused by a browser or proxy regardless of how the site is configured.
	import json

	return Response(
		json.dumps({"ring": ring, "valid_for": seconds}),
		content_type="application/json",
		headers={"Cache-Control": "no-store"},
	)


@frappe.whitelist(allow_guest=True, methods=["POST"])
def check_offer(offer_id: str):
	"""Fixed read-only call visibility probe for native phone wake handlers."""
	request = frappe.request
	user = authentic_user(request.headers.get("X-OneChat-Call-Device")) if request else None
	if not user or not valid_id(offer_id):
		return response()
	try:
		doc = frappe.get_doc(ledger.CALL, offer_id)
	except frappe.DoesNotExistError:
		return response()
	now = now_datetime()
	if not native_offers.eligible(doc, user, now) or reservations.capacity_conflict(user, offer_id, now):
		return response()
	# May expire on the phone while the app is waking. No contact details,
	# authenticated user identity or rights to claim are returned.
	remaining = min(10, int((get_datetime(reservations.deadline(doc)) - now).total_seconds()))
	return response(True, remaining) if remaining > 0 else response()
