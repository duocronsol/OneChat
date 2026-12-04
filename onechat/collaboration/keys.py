"""Canonical keys, independent of provider numbers and mutable display names."""
import hashlib
import json
import re

KEY = re.compile(r"[0-9a-f]{64}\Z")
NONCE = re.compile(r"[0-9a-f]{32}\Z")


def digest(namespace, *parts):
    return hashlib.sha256(json.dumps([namespace, *parts], ensure_ascii=True,
                                     separators=(",", ":")).encode()).hexdigest()


def roster(identities):
    if not isinstance(identities,(list,tuple)) or not 2 <= len(identities) <= 32:
        raise ValueError("Invalid participant roster")
    if not all(isinstance(i, str) and KEY.fullmatch(i) for i in identities):
        raise ValueError("Invalid participant identity")
    items = sorted(set(identities))
    if len(items) != len(identities):
        raise ValueError("Invalid participant roster")
    return digest("onechat:roster:v1", *items)


def dm_key(a, b):
    return digest("onechat:dm:v1", roster([a, b]))


def member_key(thread, identity):
    return digest("onechat:member:v1", thread, identity)


def message_key(thread, identity, nonce):
    if not isinstance(nonce, str) or not NONCE.fullmatch(nonce):
        raise ValueError("Invalid request nonce")
    return digest("onechat:message:v1", thread, identity, nonce)


def normalize_body(value):
    if not isinstance(value, str):
        raise ValueError("Invalid message")
    value = value.strip()
    if not value or len(value) > 4000 or "\x00" in value:
        raise ValueError("Invalid message")
    return value

def encode_body(body):
    # Preserve literal markup as text without bypassing Frappe's XSS filter.
    return json.dumps(normalize_body(body),ensure_ascii=True).replace("<",chr(92)+"u003c").replace(">",chr(92)+"u003e")


def decode_body(stored):
    value = json.loads(stored)
    return normalize_body(value)
