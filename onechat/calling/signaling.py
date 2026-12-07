"""WhatsApp calling event normalization and authenticated sidecar envelope.

Based on Whatomate's call webhook schema at f341507f. The transport is
not enabled by this module. The webhook owner must authenticate Meta's
raw body before passing a change here. No SDP or credentials in logs.
"""
import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass, field

MAX_BODY = 256 * 1024
MAX_SKEW = 60
ID = re.compile(r"[A-Za-z0-9_.:+/=\-]{1,256}")
EVENTS = frozenset({"ringing", "connect", "accept", "terminate", "reject", "failed", "missed"})


class SignalError(ValueError):
	pass


def checked_id(value):
	if not isinstance(value, str) or not ID.fullmatch(value):
		raise SignalError("Invalid calling identifier.")
	return value


@dataclass(frozen=True)
class CallEvent:
	phone_id: str
	call_id: str
	event: str
	direction: str
	peer: str
	timestamp: str
	sdp: str = field(default="", repr=False)
	sdp_type: str = ""
	cta_payload: str = field(default="", repr=False)
	caller_number: str = field(default="", repr=False)
	termination_status: str = ""

	def event_key(self):
		return hashlib.sha256(json.dumps([self.phone_id, self.call_id, self.event, self.timestamp, self.sdp_type], separators=(",", ":")).encode()).hexdigest()


def normalize(change, expected_phone_id):
	"""Only invoke after Meta signature and WABA account ownership validation."""
	value = change.get("value") or {}
	if change.get("field") != "calls":
		return []
	if str((value.get("metadata") or {}).get("phone_number_id")) != str(expected_phone_id):
		raise SignalError("Call event belongs to another phone number.")
	out = []
	for call in value.get("calls") or []:
		event = call.get("event")
		if event not in EVENTS:
			continue
		direction = call.get("direction") or "USER_INITIATED"
		if direction not in ("USER_INITIATED", "BUSINESS_INITIATED"):
			raise SignalError("Invalid calling direction.")
		session = call.get("session") or {}
		sdp, kind = session.get("sdp", ""), session.get("sdp_type", "")
		if not isinstance(sdp, str) or len(sdp.encode()) > MAX_BODY or kind not in ("", "offer", "answer"):
			raise SignalError("Invalid media description.")
		if bool(sdp) != bool(kind):
			raise SignalError("Incomplete media description.")
		peer = (call.get("from_user_id") or call.get("from")) if direction == "USER_INITIATED" else (call.get("to_user_id") or call.get("to"))
		# A provider-scoped user ID is not necessarily a telephone number.
		# Preserve it for call identity, and separately use an explicitly
		# supplied full phone number only when there is no numeric conflict.
		number = call.get("from" if direction == "USER_INITIATED" else "to")
		number = number if isinstance(number, str) and re.fullmatch(r"[0-9]{7,15}", number) else ""
		if number and isinstance(peer, str) and re.fullmatch(r"[0-9]{7,15}", peer) and peer != number:
			raise SignalError("Conflicting caller phone identifiers.")
		timestamp = str(call.get("timestamp") or "")
		if not timestamp.isdecimal() or len(timestamp) > 16:
			raise SignalError("Invalid calling timestamp.")
		# Attribution is optional; malformed/foreign payloads must not break
		# ordinary calls. Only the coordinator's opaque token format is kept.
		from onechat.calling.invitation_tracking import valid_payload
		cta = call.get("cta_payload") or call.get("deeplink_payload")
		cta = cta if valid_payload(cta) else ""
		out.append(CallEvent(checked_id(str(expected_phone_id)), checked_id(call.get("id")), event, direction, checked_id(peer), timestamp, sdp, kind, cta, number,
			call.get("status") if event == "terminate" and call.get("status") in ("FAILED", "COMPLETED") else ""))
	return out


def signature(secret, body, timestamp, nonce):
	if not isinstance(secret, bytes) or len(secret) < 32 or not isinstance(body, bytes) or len(body) > MAX_BODY:
		raise SignalError("Invalid service envelope.")
	checked_id(nonce)
	if type(timestamp) is not int or timestamp < 0:
		raise SignalError("Invalid service timestamp.")
	message = str(timestamp).encode() + b"\n" + nonce.encode() + b"\n" + body
	return hmac.new(secret, message, hashlib.sha256).hexdigest()


def authenticate(secret, body, timestamp, nonce, supplied, claim_nonce, now=None):
	"""claim_nonce must atomically claim a site-scoped nonce for >=120 seconds."""
	if type(timestamp) is not int or abs((time.time() if now is None else now) - timestamp) > MAX_SKEW:
		raise SignalError("Expired service envelope.")
	if not isinstance(supplied, str) or not hmac.compare_digest(signature(secret, body, timestamp, nonce), supplied):
		raise SignalError("Invalid service signature.")
	if not claim_nonce(nonce):
		raise SignalError("Replayed service envelope.")
	return True
