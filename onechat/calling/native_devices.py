"""Isolated native wake identity and exact-offer reservation. No login or media."""

import hashlib
import json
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
		# A new enrollment must not inherit provider routing from the old one.
		for field in ("ios_voip_token_ref", "ios_voip_token_digest", "android_fcm_token_ref", "android_fcm_token_digest"):
			if frappe.db.has_column(DOCTYPE, field):
				values[field] = None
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
	if remaining <= 0:
		return response()
	return response(
		True, remaining, hold_supported=frappe.conf.get("onechat_native_background_hold_pilot") is True,
		transfer_supported=frappe.conf.get("onechat_native_background_transfer_pilot") is True,
	)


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


def native_media_response(**fields):
	import json

	return Response(
		json.dumps(fields or {"ok": False}),
		content_type="application/json",
		headers={"Cache-Control": "no-store"},
	)


def media_context(offer_id):
	"""Narrowly scope native media without authenticating as a Frappe user."""
	from onechat.calling import inbound_switch

	if (
		frappe.conf.get("onechat_native_background_media_pilot") is not True
		or not valid_id(offer_id)
		or not inbound_switch.ready()
	):
		return None
	context = admission_context()
	if not context:
		return None
	user, device_id, _, scope = context
	reservations.lock_user(user)
	if admission_context(locking=True) != context:
		return None
	# Different from the device ID used by the foreground app. The background
	# media binding is valid only for the enrollment that connected this call.
	binding = hashlib.sha256(("onechat-wake-media:" + scope[-1]).encode()).hexdigest()
	return user, device_id, binding


def reserved_media(offer_id, reservation_token):
	from onechat.calling import agent, offers
	from onechat.calling.mobile_admission import owns_parent
	from onechat.calling.native_offer_policy import lease_allows_device

	ctx = media_context(offer_id)
	if (
		not ctx
		or not isinstance(reservation_token, str)
		or len(reservation_token) != 90
		or not reservation_token.startswith("N1.")
	):
		return None
	user, device_id, binding = ctx
	if not lease_allows_device(reservation_token, device_id) or reservations.capacity_conflict(
		user, offer_id, now_datetime(), locking=True
	):
		return None
	doc = ledger.lock(offer_id)
	now = now_datetime()
	if not (
		doc and doc.status == "Queued" and doc.queue_user == user and doc.provider_accepted
		and ledger.enabled() and ledger.account_enabled(doc.account)
		and direct_agent.registered(user, doc.account) and reservations.available_agent(user)
		and agent.visible(doc, user) and not owns_parent(doc.name)
		and offers.may_answer(doc, user, now) and reservations.matches(doc, user, reservation_token, now)
	):
		return None
	return doc, user, binding


@frappe.whitelist(allow_guest=True, methods=["POST"])
def ice_for_claim(offer_id: str, reservation_token: str):
	from onechat.calling.turn import ice_servers

	pending = reserved_media(offer_id, reservation_token)
	if not pending:
		return native_media_response()
	_, user, _ = pending
	return native_media_response(ok=True, ice=ice_servers(
		frappe.conf.get("onechat_voice_browser_stun"), frappe.conf.get("onechat_voice_browser_turn"),
		frappe.conf.get("onechat_voice_turn_secret"), "native-wake:" + user,
	))


@frappe.whitelist(allow_guest=True, methods=["POST"])
def connect_claim(offer_id: str, reservation_token: str, sdp: str):
	from onechat.calling import agent
	from onechat.calling.internal_signal_policy import validate_sdp

	if not isinstance(sdp, str) or not sdp.isascii():
		return native_media_response()
	try:
		sdp = validate_sdp(sdp)
	except ValueError:
		return native_media_response()
	pending = reserved_media(offer_id, reservation_token)
	if not pending:
		return native_media_response()
	doc, user, binding = pending
	result = agent.connect_locked(doc, sdp, user, binding, native=True)
	if result.get("sdp"):
		return native_media_response(
			ok=True, sdp=result["sdp"],
			hold_supported=frappe.conf.get("onechat_native_background_hold_pilot") is True,
			transfer_supported=frappe.conf.get("onechat_native_background_transfer_pilot") is True,
		)
	return native_media_response()


def owned_media(offer_id):
	from onechat.calling import agent, internal_signal_policy
	from onechat.calling.mobile_admission import owns_parent

	ctx = media_context(offer_id)
	if not ctx:
		return None
	user, _, binding = ctx
	doc = ledger.lock(offer_id)
	if not (
		doc and doc.agent == user and doc.status in ("Connected", "Held")
		and agent.visible(doc, user) and not owns_parent(doc.name)
		and internal_signal_policy.matches(doc.get("agent_device_digest"), binding)
	):
		return None
	return doc


@frappe.whitelist(allow_guest=True, methods=["POST"])
def native_media_heartbeat(offer_id: str):
	from onechat.calling.flow_assignment import schedule

	doc = owned_media(offer_id)
	if not doc:
		return native_media_response()
	doc.agent_seen_at = now_datetime()
	doc.save(ignore_permissions=True)
	schedule(doc)
	return native_media_response(ok=True, status=doc.status)


@frappe.whitelist(allow_guest=True, methods=["POST"])
def native_media_end(offer_id: str):
	from onechat.calling.agent import hangup_locked

	doc = owned_media(offer_id)
	if not doc:
		return native_media_response()
	hangup_locked(doc)
	doc.save(ignore_permissions=True)
	return native_media_response(ok=True, status=doc.status)


@frappe.whitelist(allow_guest=True, methods=["POST"])
def native_media_set_hold(offer_id: str, hold: bool):
	"""Hold or resume the enrolled phone's one native leg, not a browser leg."""
	from onechat.calling import inbound_switch
	from onechat.calling.signaling import SignalError

	if frappe.conf.get("onechat_native_background_hold_pilot") is not True or type(hold) is not bool:
		return native_media_response()
	doc = owned_media(offer_id)
	if (
		not doc or not ledger.account_enabled(doc.account)
		or doc.get("attended_phase") in ("offered", "preparing", "commit", "abort")
	):
		return native_media_response()
	desired = "Held" if hold else "Connected"
	if not hold:
		# This native pilot owns only one inbound audio leg. Leave the existing
		# multi-leg browser switch to manage paired conversations.
		others = [row[0] for row in inbound_switch.active(doc.agent) if row[0] != doc.name]
		if others or inbound_switch.other_conflict(doc.agent, doc.name, now_datetime()):
			return native_media_response()
	try:
		inbound_switch.confirmed_hold(doc, "hold" if hold else "resume")
	except SignalError:
		return native_media_response()
	if doc.status != desired:
		doc.status = desired
		doc.agent_seen_at = now_datetime()
		doc.save(ignore_permissions=True)
	return native_media_response(ok=True, status=desired)


def _native_transfer_leg(offer_id):
	if frappe.conf.get("onechat_native_background_transfer_pilot") is not True:
		return None
	doc = owned_media(offer_id)
	if (
		not doc or not ledger.account_enabled(doc.account)
		or doc.get("attended_phase") in ("offered", "preparing", "commit", "abort")
	):
		return None
	return doc


@frappe.whitelist(allow_guest=True, methods=["POST"])
def native_media_transfer_targets(offer_id: str):
	"""List only permitted direct agent destinations for this device's call."""
	from onechat.calling.agent import allowed_transfer_agents

	doc = _native_transfer_leg(offer_id)
	if not doc:
		return native_media_response()
	return native_media_response(ok=True, agents=allowed_transfer_agents(doc)[:24])


@frappe.whitelist(allow_guest=True, methods=["POST"])
def native_media_transfer(offer_id: str, target_user: str):
	"""Transfer a single device-owned leg to a currently authorized agent."""
	from onechat.calling.agent import transfer_locked
	from onechat.calling.signaling import SignalError

	if not isinstance(target_user, str) or not 0 < len(target_user) <= 140:
		return native_media_response()
	doc = _native_transfer_leg(offer_id)
	if not doc:
		return native_media_response()
	try:
		transfer_locked(doc, target_user=target_user, confirm_detach=True)
	except SignalError:
		frappe.db.rollback()
		return native_media_response(ok=False, ambiguous=True)
	except (frappe.PermissionError, frappe.ValidationError):
		frappe.db.rollback()
		return native_media_response()
	return native_media_response(ok=True, status="Queued")
