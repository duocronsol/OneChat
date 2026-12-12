"""Pure, bounded credential format for read-only native call wake checks."""

import hashlib
import hmac
import re
import secrets

from onechat.calling.native_offer_policy import valid_id

CREDENTIAL = re.compile(r"NCD1\.([a-f0-9]{64})\.([A-Za-z0-9_-]{43})\Z")


def device_key(device_id):
	if not valid_id(device_id):
		return None
	return hashlib.sha256(("onechat-native-call-device:" + device_id).encode()).hexdigest()


def issue(device_id):
	if not device_key(device_id):
		raise ValueError("Invalid native device ID")
	return "NCD1." + device_id + "." + secrets.token_urlsafe(32)


def digest(credential):
	return hashlib.sha256(credential.encode()).hexdigest()


def raw_device_id(credential):
	value = CREDENTIAL.fullmatch(credential) if isinstance(credential, str) else None
	return value[1] if value else None


def parse(credential):
	return device_key(raw_device_id(credential))


def matching(credential, stored):
	return bool(
		parse(credential) and isinstance(stored, str) and hmac.compare_digest(digest(credential), stored)
	)
