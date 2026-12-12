"""Private, opt-in Apple PushKit enrollment and exact-call delivery data.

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
ORIGIN = re.compile(r"https://[a-z0-9.-]{1,253}\Z")
TOKEN_COLUMN = "ios_voip_token_ref"
DIGEST_COLUMN = "ios_voip_token_digest"


def pilot_origin():
	origin = frappe.conf.get("onechat_native_ios_pushkit_origin")
	if (
		frappe.conf.get("onechat_native_ios_pushkit_pilot") is not True
		or frappe.conf.get("onechat_native_background_media_pilot") is not True
		or frappe.conf.get("onechat_native_wake_claim_pilot") is not True
		or not isinstance(origin, str)
		or not ORIGIN.fullmatch(origin)
		or "." not in (urlsplit(origin).hostname or "")
		or not native_devices.ready()
		or not frappe.db.has_column(native_devices.DOCTYPE, TOKEN_COLUMN)
		or not frappe.db.has_column(native_devices.DOCTYPE, DIGEST_COLUMN)
	):
		return None
	return origin


@frappe.whitelist(allow_guest=True, methods=["POST"])
def update_ios(token: str, origin: str):
	"""Replace a token only in the enrolled iOS device's own record."""
	canonical = pilot_origin()
	if not canonical or origin != canonical or not isinstance(token, str) or (token and not TOKEN.fullmatch(token)):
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
		native_devices.DOCTYPE, key, ["platform", TOKEN_COLUMN, DIGEST_COLUMN], as_dict=True, for_update=True
	)
	if not row or row.platform != "iOS":
		return native_devices.native_media_response()
	token_digest = hashlib.sha256(token.encode()).hexdigest() if token else None
	if row.get(DIGEST_COLUMN) != token_digest or bool(row.get(TOKEN_COLUMN)) != bool(token):
		frappe.db.set_value(
			native_devices.DOCTYPE, key,
			{TOKEN_COLUMN: encrypt(token) if token else None, DIGEST_COLUMN: token_digest},
		)
	return native_devices.native_media_response(ok=True)


def delivery_target(offer_id, key):
	"""Return an exact eligible recipient and bounded call frame to trusted code."""
	origin = pilot_origin()
	if not origin or not valid_id(offer_id) or not valid_id(key):
		return None
	now = now_datetime()
	row = frappe.db.get_value(
		native_devices.DOCTYPE, key,
		["user", "platform", "expires_at", "session_ref", "secret_digest", DIGEST_COLUMN, TOKEN_COLUMN],
		as_dict=True,
	)
	if not row or row.platform != "iOS" or row.expires_at <= now or not row.get(TOKEN_COLUMN):
		return None
	try:
		token = decrypt(row.get(TOKEN_COLUMN))
		sid = decrypt(row.session_ref)
		doc = frappe.get_doc(ledger.CALL, offer_id)
	except (frappe.DoesNotExistError, frappe.ValidationError):
		return None
	digest = row.get(DIGEST_COLUMN)
	if (
		not isinstance(token, str) or not TOKEN.fullmatch(token)
		or hashlib.sha256(token.encode()).hexdigest() != digest
		or not valid_id(row.secret_digest)
		or not direct_agent.registered(row.user, doc.account)
		or not native_message_push.live_session(row.user, sid)
		or not native_offers.eligible(doc, row.user, now)
		or reservations.capacity_conflict(row.user, offer_id, now)
		# Do not select an ambiguous device token, even during account switching.
		or frappe.db.count(native_devices.DOCTYPE, {DIGEST_COLUMN: digest, "expires_at": [">", now]}) != 1
	):
		return None
	seconds = min(30, int((get_datetime(reservations.deadline(doc)) - now).total_seconds()))
	if seconds < 2:
		return None
	binding = hashlib.sha256(("onechat-ios-wake-v1:" + row.secret_digest).encode()).hexdigest()
	scope = native_offers.scoped_offer([binding, origin], doc)
	identifier = str(uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(scope, separators=(",", ":"))))
	expires = int(time.time()) + seconds
	return {
		"push_token": token,
		"expires": expires,
		"payload": {
			"aps": {},
			"onechat": {"v": 1, "origin": origin, "uuid": identifier, "offer": offer_id,
				"binding": binding, "expires": expires},
		},
	}
