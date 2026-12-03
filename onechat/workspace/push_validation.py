"""Validate untrusted browser subscription fields without making network calls."""
import base64
import hashlib
import re
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric import ec

HOSTS = {"fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com"}
PATH = re.compile(r"/[A-Za-z0-9._~:/+-]{1,2047}\Z")
B64 = re.compile(r"[A-Za-z0-9_-]+\Z")


def encode(data):
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def decode(value, length):
    if not isinstance(value, str) or len(value) > 128 or not B64.fullmatch(value):
        raise ValueError("Invalid push key")
    raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    if len(raw) != length or encode(raw) != value:
        raise ValueError("Invalid push key")
    return raw


def endpoint_id(endpoint):
    if not isinstance(endpoint, str) or len(endpoint) > 2048 or any(ord(c) < 33 for c in endpoint):
        raise ValueError("Invalid push endpoint")
    p = urlsplit(endpoint)
    if (p.scheme != "https" or p.hostname not in HOSTS or
        p.netloc != p.hostname or p.query or p.fragment or
        not PATH.fullmatch(p.path) or any(x in (".", "..") for x in p.path.split("/"))):
        raise ValueError("Unsupported push endpoint")
    return hashlib.sha256(endpoint.encode()).hexdigest()


def validate(subscription):
    if not isinstance(subscription, dict):
        raise ValueError("Invalid push subscription")
    endpoint = subscription.get("endpoint")
    key = endpoint_id(endpoint)
    keys = subscription.get("keys")
    if not isinstance(keys, dict):
        raise ValueError("Invalid push keys")
    public = decode(keys.get("p256dh"), 65)
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public)
    if public[0] != 4:
        raise ValueError("Invalid public key")
    auth = decode(keys.get("auth"), 16)
    return key, {"endpoint": endpoint, "keys": {"p256dh": encode(public), "auth": encode(auth)}}
