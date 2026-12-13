"""First-party-only provider I/O. Credentials come from local secret mounts."""

import base64
import json
import os
import re
import time
from pathlib import Path

from onechat.calling.native_call_push_policy import apns_request, fcm_request, receipt

APPLE_ID = re.compile(r"[A-Z0-9]{10}\Z")
SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"


def _secret_file(name):
	value = os.environ.get(name)
	if not value:
		return None
	path = Path(value)
	if not path.is_absolute() or not path.is_file():
		return None
	with path.open("rb") as f:
		data = f.read(16385)
	return data if 0 < len(data) <= 16384 else None


def _b64(data):
	return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _apple_bearer():
	from cryptography.hazmat.primitives import hashes, serialization
	from cryptography.hazmat.primitives.asymmetric import ec
	from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

	team = os.environ.get("ONECHAT_NATIVE_APNS_TEAM", "")
	key_id = os.environ.get("ONECHAT_NATIVE_APNS_KEY_ID", "")
	if not APPLE_ID.fullmatch(team) or not APPLE_ID.fullmatch(key_id):
		return None
	pem = _secret_file("ONECHAT_NATIVE_APNS_KEY_FILE")
	if not pem:
		return None
	key = serialization.load_pem_private_key(pem, password=None)
	if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
		return None
	parts = [{"alg": "ES256", "kid": key_id}, {"iss": team, "iat": int(time.time())}]
	body = ".".join(_b64(json.dumps(part, separators=(",", ":")).encode()) for part in parts)
	r, s = decode_dss_signature(key.sign(body.encode(), ec.ECDSA(hashes.SHA256())))
	return body + "." + _b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))


def _firebase_bearer(http, project):
	from google.auth import jwt
	from google.auth.crypt import RSASigner

	raw = _secret_file("ONECHAT_NATIVE_FCM_CREDENTIAL_FILE")
	if not raw:
		return None
	info = json.loads(raw)
	if (
		not isinstance(info, dict)
		or info.get("type") != "service_account"
		or info.get("project_id") != project
		or info.get("token_uri") != GOOGLE_TOKEN_URL
		or not isinstance(info.get("client_email"), str)
	):
		return None
	now = int(time.time())
	assertion = jwt.encode(
		RSASigner.from_service_account_info(info),
		{
			"iss": info["client_email"],
			"aud": GOOGLE_TOKEN_URL,
			"scope": SCOPE,
			"iat": now,
			"exp": now + 300,
		},
	).decode()
	result = http.post(
		GOOGLE_TOKEN_URL,
		data={
			"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
			"assertion": assertion,
		},
	)
	if result.status_code != 200:
		return None
	token = result.json().get("access_token")
	return (
		token
		if isinstance(token, str)
		and 0 < len(token) <= 8192
		and token.isascii()
		and not any(c.isspace() for c in token)
		else None
	)


def send(provider, target, *, refresh):
	"""At most one attempt. No non-HTTPS destinations, redirects or retry."""
	import httpx

	if provider == "apns":
		mode = os.environ.get("ONECHAT_NATIVE_APNS_ENV")
		if mode not in {"sandbox", "production"}:
			return "skipped"

		def build(current):
			return apns_request(current, sandbox=mode == "sandbox")
	elif provider == "fcm":
		project = os.environ.get("ONECHAT_NATIVE_FCM_PROJECT")

		def build(current):
			return fcm_request(current, project=project)
	else:
		return "skipped"
	req = build(target)
	if req is None:
		return "skipped"
	with httpx.Client(
		timeout=httpx.Timeout(3.0, connect=2.0),
		http2=req.http2_required,
		http1=not req.http2_required,
		follow_redirects=False,
		trust_env=False,
	) as http:
		bearer = _apple_bearer() if provider == "apns" else _firebase_bearer(http, project)
		# Computing credentials can consume time; rebuild with the current expiry.
		current = refresh() if bearer else None
		if not current or any(
			current.get(key) != target.get(key)
			for key in ("push_token", "token_digest", "enrollment_digest", "enrollment_modified")
		):
			return "skipped"
		req = build(current)
		if req is None:
			return "skipped"
		headers = {**req.headers, "authorization": "Bearer " + bearer}
		with http.stream("POST", req.url, headers=headers, json=req.body) as response:
			if req.http2_required and response.http_version != "HTTP/2":
				return "unknown"
			if response.status_code == 200:
				return receipt(provider, 200, {})
			body = bytearray()
			for chunk in response.iter_bytes(chunk_size=4096):
				if len(body) + len(chunk) > 4096:
					return "unknown"
				body.extend(chunk)
			try:
				payload = json.loads(body)
			except (ValueError, UnicodeError):
				payload = None
			return receipt(provider, response.status_code, payload)
