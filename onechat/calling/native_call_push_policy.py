"""Provider request/receipt policy for the first-party native incoming-call pilot.

This module makes no network requests and never stores credentials. Invoke it
only with a freshly revalidated target from the native call dispatcher.
"""

import re
import time
import uuid
from dataclasses import dataclass

_HEX = re.compile(r"[a-f0-9]{64}\Z")
_APNS_DEVICE = re.compile(r"(?:[a-f0-9]{2}){16,128}\Z")
_FCM_DEVICE = re.compile(r"[a-zA-Z0-9_:-]{32,512}\Z")
_FCM_PROJECT = re.compile(r"[a-z][a-z0-9-]{4,28}[a-z0-9]\Z")
_ORIGIN = re.compile(r"https://[a-z0-9.-]{1,253}\Z")
_APNS_TOPIC = "com.duocron.onechat.voip"
_APNS_HOST = {False: "https://api.push.apple.com", True: "https://api.sandbox.push.apple.com"}
_FCM_URL = "https://fcm.googleapis.com/v1/projects/{}/messages:send"
_ANDROID_FIELDS = {"onechat_transport", "origin", "offer", "binding", "expires"}
_IOS_FIELDS = {"v", "origin", "uuid", "offer", "binding", "expires"}


@dataclass(frozen=True, repr=False)
class NativeCallRequest:
	url: str
	headers: dict
	body: dict
	http2_required: bool = False


def _valid(pattern, value):
	return isinstance(value, str) and pattern.fullmatch(value) is not None


def _valid_origin(origin):
	return _valid(_ORIGIN, origin) and "." in origin.removeprefix("https://") and not origin.endswith(".")


def _window(target, now):
	if not isinstance(target, dict) or type(target.get("expires")) is not int:
		return 0
	ttl = target["expires"] - (int(time.time()) if now is None else now)
	return ttl if type(ttl) is int and 1 <= ttl <= 30 else 0


def apns_request(target, *, sandbox, now=None):
	"""A fixed OneChat VoIP topic over APNs HTTP/2; no generic fallback."""
	if not _window(target, now) or type(sandbox) is not bool:
		return None
	token = target.get("push_token")
	payload = target.get("payload")
	if not _valid(_APNS_DEVICE, token) or not isinstance(payload, dict) or set(payload) != {"aps", "onechat"}:
		return None
	frame = payload.get("onechat")
	if (
		payload.get("aps") != {}
		or not isinstance(frame, dict)
		or set(frame) != _IOS_FIELDS
		or type(frame["v"]) is not int
		or frame["v"] != 1
		or type(frame["expires"]) is not int
		or frame["expires"] != target["expires"]
		or not _valid_origin(frame["origin"])
		or not _valid(_HEX, frame["offer"])
		or not _valid(_HEX, frame["binding"])
		or not isinstance(frame["uuid"], str)
		or len(frame["uuid"]) != 36
	):
		return None
	try:
		call_id = str(uuid.UUID(frame["uuid"]))
	except ValueError:
		return None
	if call_id != frame["uuid"]:
		return None
	return NativeCallRequest(
		url=_APNS_HOST[sandbox] + "/3/device/" + token,
		headers={
			"apns-topic": _APNS_TOPIC,
			"apns-push-type": "voip",
			"apns-priority": "10",
			"apns-expiration": "0",
			"apns-id": call_id,
		},
		body={"aps": {}, "onechat": dict(frame)},
		http2_required=True,
	)


def fcm_request(target, *, project, now=None):
	"""Data only: do not let a second notification handler surface a call."""
	ttl = _window(target, now)
	if not ttl or not _valid(_FCM_PROJECT, project):
		return None
	token = target.get("push_token")
	frame = target.get("payload")
	if (
		not _valid(_FCM_DEVICE, token)
		or not isinstance(frame, dict)
		or set(frame) != _ANDROID_FIELDS
		or frame["onechat_transport"] != "native-call-v1"
		or frame["expires"] != str(target["expires"])
		or not _valid_origin(frame["origin"])
		or not _valid(_HEX, frame["offer"])
		or not _valid(_HEX, frame["binding"])
	):
		return None
	return NativeCallRequest(
		url=_FCM_URL.format(project),
		headers={},
		body={
			"message": {
				"token": token,
				"data": dict(frame),
				"android": {"priority": "HIGH", "ttl": f"{ttl}s"},
			}
		},
	)


def receipt(provider, status, payload):
	"""Only explicit unregistration is safe to retire, never an auth or config error."""
	if provider not in {"apns", "fcm"} or type(status) is not int:
		return "unknown"
	if status == 200:
		return "accepted"
	if not isinstance(payload, dict):
		return "unknown"
	if provider == "apns" and status == 410 and payload.get("reason") == "Unregistered":
		return "retire"
	if provider == "fcm" and status == 404:
		error = payload.get("error")
		if isinstance(error, dict) and isinstance(error.get("details"), list):
			for detail in error["details"]:
				if (
					isinstance(detail, dict)
					and detail.get("@type") == "type.googleapis.com/google.firebase.fcm.v1.FcmError"
					and detail.get("errorCode") == "UNREGISTERED"
				):
					return "retire"
	if 400 <= status < 500 and status not in {408, 425, 429}:
		return "failed"
	return "unknown"
