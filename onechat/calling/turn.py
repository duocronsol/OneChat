"""Short-lived coturn REST credentials. No static TURN secret reaches the browser."""
import base64
import hashlib
import hmac
import time
import re

TURN_URL = re.compile(r"^turns?:[A-Za-z0-9.\-]+(?::[0-9]{1,5})?(?:\?transport=(?:udp|tcp))?$")


def ice_servers(stun, turn, secret, user, now=None):
	result = []
	if isinstance(stun, list):
		urls = [url for url in stun[:4] if isinstance(url, str) and url.startswith("stun:")]
		if urls:
			result.append({"urls": urls})
	if not isinstance(turn, list) or not isinstance(secret, str) or len(secret.encode()) < 32:
		return result
	urls = [url for url in turn[:4] if isinstance(url, str) and TURN_URL.fullmatch(url)]
	if not urls:
		return result
	# Credential expiry covers the sidecar's maximum 2h call lifetime and
	# avoids exposing the user's email address to the media relay.
	identity = hashlib.sha256(user.encode()).hexdigest()[:24]
	username = f"{int(time.time() if now is None else now) + 7500}:{identity}"
	credential = base64.b64encode(hmac.new(secret.encode(), username.encode(), hashlib.sha1).digest()).decode()
	result.append({"urls": urls, "username": username, "credential": credential})
	return result
