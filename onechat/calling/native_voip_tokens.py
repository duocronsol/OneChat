"""Private, opt-in APNs and Firebase enrollment and exact-call delivery data.

Nothing in this module sends a push. A first-party worker must recheck and
consume the target at dispatch time, never expose it through RPC or logs.
"""

import hashlib
import json
import re
import time
import uuid
from urllib.parse import urlsplit

import frappe
from frappe.utils import get_datetime, now_datetime
from frappe.utils.password import decrypt, encrypt

from onechat.calling import direct_agent, ledger, native_devices, native_offers, reservations
from onechat.calling import native_device_policy as device_policy
from onechat.calling.native_offer_policy import valid_id
from onechat.workspace import native_message_push

TOKEN = re.compile(r"(?:[a-f0-9]{2}){16,128}\Z")
FCM_TOKEN = re.compile(r"[a-zA-Z0-9_:-]{32,512}\Z")
ORIGIN = re.compile(r"https://[a-z0-9.-]{1,253}\Z")
TOKEN_COLUMN = "ios_voip_token_ref"
DIGEST_COLUMN = "ios_voip_token_digest"
ANDROID_TOKEN_COLUMN = "android_fcm_token_ref"
ANDROID_DIGEST_COLUMN = "android_fcm_token_digest"


def pilot_origin(platform="iOS"):
	if platform == "iOS":
		prefix = "onechat_native_ios_pushkit"
		token_column, digest_column = TOKEN_COLUMN, DIGEST_COLUMN
	elif platform == "Android":
		prefix = "onechat_native_android_telecom_fcm"
		token_column, digest_column = ANDROID_TOKEN_COLUMN, ANDROID_DIGEST_COLUMN
	else:
		return None
	origin = frappe.conf.get(prefix + "_origin")
	if (
		frappe.conf.get(prefix + "_pilot") is not True
		or frappe.conf.get("onechat_native_background_media_pilot") is not True
		or frappe.conf.get("onechat_native_wake_claim_pilot") is not True
		or not isinstance(origin, str)
		or not ORIGIN.fullmatch(origin)
		or "." not in (urlsplit(origin).hostname or "")
		or not native_devices.ready()
		or not frappe.db.has_column(native_devices.DOCTYPE, token_column)
		or not frappe.db.has_column(native_devices.DOCTYPE, digest_column)
	):
		return None
	return origin


@frappe.whitelist(allow_guest=True, methods=["POST"])
def update_ios(token: str, origin: str):
	"""Replace a token only in the enrolled iOS device's own record."""
	return _update(token, origin, "iOS", TOKEN, TOKEN_COLUMN, DIGEST_COLUMN)


@frappe.whitelist(allow_guest=True, methods=["POST"])
def update_android(token: str, origin: str):
	"""Replace a Firebase token only in the enrolled Android device's own record."""
	return _update(token, origin, "Android", FCM_TOKEN, ANDROID_TOKEN_COLUMN, ANDROID_DIGEST_COLUMN)


def _update(token, origin, platform, pattern, token_column, digest_column):
	canonical = pilot_origin(platform)
	if (
		not canonical
		or origin != canonical
		or not isinstance(token, str)
		or (token and not pattern.fullmatch(token))
	):
		return native_devices.native_media_response()
	ctx = native_devices.admission_context()
	if not ctx:
		return native_devices.native_media_response()
	user, device_id, _, _ = ctx
	reservations.lock_user(user)
	if native_devices.admission_context(locking=True) != ctx:
		return native_devices.native_media_response()
	key = device_policy.device_key(device_id)
	row = frappe.db.get_value(
		native_devices.DOCTYPE, key, ["platform", token_column, digest_column], as_dict=True, for_update=True
	)
	if not row or row.platform != platform:
		return native_devices.native_media_response()
	token_digest = hashlib.sha256(token.encode()).hexdigest() if token else None
	if row.get(digest_column) != token_digest or bool(row.get(token_column)) != bool(token):
		frappe.db.set_value(
			native_devices.DOCTYPE,
			key,
			{token_column: encrypt(token) if token else None, digest_column: token_digest},
		)
	return native_devices.native_media_response(ok=True)


def delivery_target(offer_id, key, *, expected_epoch=None):
	"""Return an exact eligible recipient and bounded call frame to trusted code."""
	return _delivery_target(offer_id, key, "iOS", TOKEN, TOKEN_COLUMN, DIGEST_COLUMN, expected_epoch)


def delivery_target_android(offer_id, key, *, expected_epoch=None):
	"""Return a short-lived, Firebase data-only frame to first-party code."""
	return _delivery_target(
		offer_id, key, "Android", FCM_TOKEN, ANDROID_TOKEN_COLUMN, ANDROID_DIGEST_COLUMN, expected_epoch
	)


def _delivery_target(offer_id, key, platform, pattern, token_column, digest_column, expected_epoch):
	origin = pilot_origin(platform)
	if not origin or not valid_id(offer_id) or not valid_id(key):
		return None
	now = now_datetime()
	row = frappe.db.get_value(
		native_devices.DOCTYPE,
		key,
		[
			"user",
			"platform",
			"expires_at",
			"session_ref",
			"secret_digest",
			"modified",
			digest_column,
			token_column,
		],
		as_dict=True,
	)
	if not row or row.platform != platform or row.expires_at <= now or not row.get(token_column):
		return None
	try:
		token = decrypt(row.get(token_column))
		sid = decrypt(row.session_ref)
		doc = frappe.get_doc(ledger.CALL, offer_id)
	except (frappe.DoesNotExistError, frappe.ValidationError):
		return None
	digest = row.get(digest_column)
	if (
		not isinstance(token, str)
		or not pattern.fullmatch(token)
		or hashlib.sha256(token.encode()).hexdigest() != digest
		or not valid_id(row.secret_digest)
		or not direct_agent.registered(row.user, doc.account)
		or not native_message_push.live_session(row.user, sid)
		or not native_offers.eligible(doc, row.user, now)
		or reservations.capacity_conflict(row.user, offer_id, now)
		# Do not select an ambiguous device token, even during account switching.
		or frappe.db.count(native_devices.DOCTYPE, {digest_column: digest, "expires_at": [">", now]}) != 1
	):
		return None
	if expected_epoch is not None:
		from onechat.calling.native_push_outbox import epoch_for

		if not doc.get("prepared") or not valid_id(expected_epoch) or epoch_for(doc) != expected_epoch:
			return None
	common = {
		"push_token": token,
		"token_digest": digest,
		"enrollment_digest": row.secret_digest,
		"enrollment_modified": row.modified,
	}
	seconds = min(30, int((get_datetime(reservations.deadline(doc)) - now).total_seconds()))
	if seconds < 2:
		return None
	expires = int(time.time()) + seconds
	if platform == "Android":
		binding = hashlib.sha256(("onechat-android-telecom-v1:" + row.secret_digest).encode()).hexdigest()
		return {
			**common,
			"expires": expires,
			"payload": {
				"onechat_transport": "native-call-v1",
				"origin": origin,
				"offer": offer_id,
				"binding": binding,
				"expires": str(expires),
			},
		}
	binding = hashlib.sha256(("onechat-ios-wake-v1:" + row.secret_digest).encode()).hexdigest()
	scope = native_offers.scoped_offer([binding, origin], doc)
	identifier = str(uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(scope, separators=(",", ":"))))
	return {
		**common,
		"expires": expires,
		"payload": {
			"aps": {},
			"onechat": {
				"v": 1,
				"origin": origin,
				"uuid": identifier,
				"offer": offer_id,
				"binding": binding,
				"expires": expires,
			},
		},
	}


def retire(platform, key, target):
	"""Act only on an explicit provider unregistration for this exact enrollment."""
	if platform == "iOS":
		token_col, digest_col = TOKEN_COLUMN, DIGEST_COLUMN
	elif platform == "Android":
		token_col, digest_col = ANDROID_TOKEN_COLUMN, ANDROID_DIGEST_COLUMN
	else:
		return
	row = frappe.db.get_value(
		native_devices.DOCTYPE,
		key,
		["platform", "secret_digest", "modified", digest_col],
		as_dict=True,
		for_update=True,
	)
	if (
		row
		and row.platform == platform
		and row.secret_digest == target.get("enrollment_digest")
		and row.modified == target.get("enrollment_modified")
		and row.get(digest_col) == target.get("token_digest")
	):
		frappe.db.set_value(native_devices.DOCTYPE, key, {token_col: None, digest_col: None})
