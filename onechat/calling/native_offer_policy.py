"""Bounded, site/session/device/route-scoped native offer proofs."""

import base64
import hashlib
import hmac
import json
import re
import secrets

ID = re.compile(r"[a-f0-9]{64}\Z")
PROOF = re.compile(r"([0-9]{1,12})\.([a-f0-9]{64})\Z")
SECONDS = 12


def valid_id(value):
	return isinstance(value, str) and bool(ID.fullmatch(value))


def issue(key, scope, now_epoch, seconds=SECONDS):
	until = now_epoch + min(SECONDS, seconds)
	body = json.dumps(["onechat-native-offer-v1", scope, until], ensure_ascii=True, separators=(",", ":"))
	signature = hmac.new(key, body.encode(), hashlib.sha256).hexdigest()
	return f"{until}.{signature}"


def verify(key, scope, now_epoch, proof):
	match = PROOF.fullmatch(proof) if isinstance(proof, str) else None
	if not match:
		return False
	remaining = int(match[1]) - now_epoch
	if not 1 <= remaining <= SECONDS:
		return False
	return hmac.compare_digest(issue(key, scope, now_epoch, remaining), proof)


def _digest_device(device):
	if not valid_id(device):
		raise ValueError("Invalid call device")
	return base64.urlsafe_b64encode(hashlib.sha256(device.encode()).digest()).decode().rstrip("=")


def issue_lease(device):
	"""Keep the native lease within the existing server token size bound."""
	return "N1." + _digest_device(device) + "." + secrets.token_urlsafe(32)


def lease_allows_device(lease, device):
	# Browser leases use a single URL-safe component, never the native prefix.
	if not isinstance(lease, str) or not lease.startswith("N1."):
		return True
	try:
		parts = lease.split(".")
		return len(parts) == 3 and hmac.compare_digest(parts[1], _digest_device(device))
	except (TypeError, ValueError):
		return False
