"""Isolated native wake identity and exact-offer reservation. No login or media."""

import time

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
		reservations.lock_user(frappe.session.user)
		# Logout or opting out must work after the feature flag is disabled.
		frappe.db.delete(DOCTYPE, {"name": key, "user": frappe.session.user})
	return {"ok": True}


def authentic_user(credential, *, locking=False):
	key = policy.parse(credential)
	if not key or not ready():
		return None
	row = frappe.db.get_value(
		DOCTYPE, key, ["secret_digest", "user", "expires_at", "session_ref"], as_dict=True, for_update=locking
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


def response(ring=False, seconds=0, **extra):
	# A real Werkzeug response prevents an authentication result from being
	# reused by a browser or proxy regardless of how the site is configured.
	import json

	return Response(
		json.dumps({"ring": ring, "valid_for": seconds, **extra}),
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


def admission_context(*, locking=False):
	"""Do not install a Frappe session or dispatch to a general-purpose RPC."""
	if frappe.conf.get("onechat_native_wake_claim_pilot") is not True or not frappe.request:
		return None
	credential = frappe.request.headers.get("X-OneChat-Call-Device")
	user = authentic_user(credential, locking=locking)
	device_id = policy.raw_device_id(credential)
	secret = frappe.conf.get("encryption_key")
	if not user or not device_id or not isinstance(secret, str) or len(secret) < 32:
		return None
	# Rotation invalidates a proof even for the same username, device and route.
	scope = ["onechat-wake-claim-v1", frappe.local.site, user, device_id, policy.digest(credential)]
	return user, device_id, secret.encode(), scope


@frappe.whitelist(allow_guest=True, methods=["POST"])
def prepare_claim(offer_id: str):
	"""Mint a short-lived proof for one exact route and enrolled device."""
	ctx = admission_context()
	if not ctx or not valid_id(offer_id):
		return response()
	user, _, secret, scope = ctx
	try:
		doc = frappe.get_doc(ledger.CALL, offer_id)
	except frappe.DoesNotExistError:
		return response()
	now = now_datetime()
	if not native_offers.eligible(doc, user, now) or reservations.capacity_conflict(user, offer_id, now):
		return response()
	seconds = min(10, int((get_datetime(reservations.deadline(doc)) - now).total_seconds()))
	if seconds <= 0:
		return response()
	from onechat.calling.native_offer_policy import issue

	return response(True, seconds, proof=issue(secret, native_offers.scoped_offer(scope, doc), int(time.time()), seconds))


@frappe.whitelist(allow_guest=True, methods=["POST"])
def claim_offer(offer_id: str, proof: str):
	"""Reserve, but do not answer; share the browser's user and call locks."""
	ctx = admission_context()
	if not ctx or not valid_id(offer_id):
		return response()
	user, device_id, secret, scope = ctx
	reservations.lock_user(user)
	# Recheck the device after the serialization boundary. Enrollment uses
	# this same lock; a rotated key cannot reserve on an old proof.
	if admission_context(locking=True) != ctx or reservations.capacity_conflict(
		user, offer_id, now_datetime(), locking=True
	):
		return response()
	doc = ledger.lock(offer_id)
	now = now_datetime()
	from onechat.calling.native_offer_policy import issue_lease, verify

	if not native_offers.eligible(doc, user, now) or not verify(
		secret, native_offers.scoped_offer(scope, doc), int(time.time()), proof
	):
		return response()
	from onechat.calling.mobile_admission import require_legacy_parent

	require_legacy_parent(offer_id)
	result = reservations.issue(doc, user, now, token=issue_lease(device_id))
	if result["seconds"] <= 0:
		return response()
	doc.save(ignore_permissions=True)
	return response(True, result["seconds"], reservation_token=result["token"])



@frappe.whitelist(allow_guest=True, methods=["POST"])
def release_claim(offer_id: str, reservation_token: str):
	"""Release only this device's unused claim, never decline the call."""
	from onechat.calling.native_offer_policy import lease_allows_device

	ctx = admission_context()
	if ctx and valid_id(offer_id) and isinstance(reservation_token, str):
		user, device_id, _, _ = ctx
		if reservation_token.startswith("N1.") and lease_allows_device(reservation_token, device_id):
			reservations.lock_user(user)
			if admission_context(locking=True) == ctx:
				doc = ledger.lock(offer_id)
				if doc and reservations.matches(doc, user, reservation_token, now_datetime()):
					reservations.clear(doc)
					doc.save(ignore_permissions=True)
	return response()
