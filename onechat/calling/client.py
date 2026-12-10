"""Private, signed Frappe-to-voice control client."""
import json
import time
from urllib.parse import urlsplit
from uuid import uuid4

import requests

from onechat.calling.signaling import MAX_BODY, SignalError, signature


def request_voice(site, phone_id, call_id, op, sdp=None, prompt=None, prompts=None, *, mobile=None, conference=None, splice=None, conversion=None):
	import frappe

	base = str(frappe.conf.get("onechat_voice_url") or "").rstrip("/")
	secret = str(frappe.conf.get("onechat_voice_secret") or "").encode()
	try:
		url = urlsplit(base)
	except ValueError:
		raise SignalError("Invalid voice service configuration.") from None
	if (url.scheme not in ("http", "https") or not url.hostname or url.username or url.password
		or url.path or url.query or url.fragment
		or (url.scheme == "http" and url.hostname not in ("127.0.0.1", "::1", "localhost"))):
		raise SignalError("Invalid voice service configuration.")
	payload = {"site": site, "account": phone_id, "call": call_id, "op": op}
	if mobile is not None:
		from onechat.calling.mobile_media import validate_fields
		payload.update(validate_fields(op,mobile))
	if conference is not None:
		if mobile is not None:
			raise SignalError("Invalid mixed media scope.")
		from onechat.calling.conference_media import validate_fields
		payload.update(validate_fields(op, conference))
	if splice is not None:
		if mobile is not None or conference is not None or sdp is not None or prompt is not None or prompts is not None:
			raise SignalError("Invalid mixed media scope.")
		from onechat.calling.internal_transfer import validate_fields
		payload.update(validate_fields(op,splice))
	if conversion is not None:
		if any(value is not None for value in (mobile,conference,splice,sdp,prompt,prompts)):
			raise SignalError("Invalid mixed media scope.")
		from onechat.calling.conference_conversion import validate_fields
		payload.update(validate_fields(op,conversion))
	if sdp is not None:
		payload["sdp"] = sdp
	if prompt is not None:
		payload["prompt"] = prompt
	if prompts is not None:
		payload["prompts"] = prompts
	body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
	stamp, nonce = int(time.time()), uuid4().hex
	headers = {"Content-Type": "application/json", "X-Voice-Timestamp": str(stamp),
		"X-Voice-Nonce": nonce, "X-Voice-Signature": signature(secret, body, stamp, nonce)}
	try:
		with requests.post(base + "/v1/session", data=body, headers=headers, timeout=(3, 18),
			allow_redirects=False, stream=True) as response:
			if response.status_code != 200:
				raise SignalError("Voice service rejected the request.")
			raw = response.raw.read(MAX_BODY + 1, decode_content=True)
			if len(raw) > MAX_BODY:
				raise SignalError("Voice service response exceeded limit.")
			value = json.loads(raw)
			if not isinstance(value, dict):
				raise SignalError("Invalid voice service response.")
			return value
	except SignalError:
		raise
	except (requests.RequestException, ValueError, OSError):
		raise SignalError("Voice service unavailable.") from None
