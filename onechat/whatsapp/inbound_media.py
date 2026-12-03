"""Bounded direct Meta Cloud API media retrieval (no storage or provider writes)."""
import base64
import hashlib
import hmac
import json
import re
import time
from urllib.parse import urlsplit

import requests

GRAPH_HOST = "graph.facebook.com"
MEDIA_HOSTS = {GRAPH_HOST, "lookaside.fbsbx.com"}
MAX_BYTES = 100 * 1024 * 1024
METADATA_BYTES = 64 * 1024
TOTAL_SECONDS = 45


def trusted_url(url, hosts):
    if not isinstance(url, str) or len(url) > 8192 or any(ord(c) < 33 for c in url):
        raise ValueError("Invalid media URL")
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.hostname not in hosts or
            parts.username is not None or parts.password is not None or
            parts.port not in (None, 443) or parts.fragment):
        raise ValueError("Untrusted media URL")
    return url


def read_bounded(response, limit, deadline):
    length = response.headers.get("Content-Length")
    if length is not None and (not length.isdecimal() or int(length) > limit):
        raise ValueError("Media exceeds byte limit")
    data = bytearray()
    for chunk in response.iter_content(chunk_size=64 * 1024):
        if time.monotonic() > deadline:
            raise TimeoutError("Media deadline exceeded")
        if len(data) + len(chunk) > limit:
            raise ValueError("Media exceeds byte limit")
        data.extend(chunk)
    return bytes(data)


def digest_matches(data, expected):
    if not isinstance(expected, str):
        return False
    digest = hashlib.sha256(data).digest()
    return (hmac.compare_digest(digest.hex(), expected.lower()) or
            hmac.compare_digest(base64.b64encode(digest).decode("ascii"), expected))


def fetch(account, media_id, limit):
    if not isinstance(media_id, str) or not re.fullmatch(r"[0-9]{1,64}", media_id):
        raise ValueError("Invalid media identifier")
    version = str(account.version or "")
    if not re.fullmatch(r"v[0-9]+\.[0-9]+", version):
        raise ValueError("Invalid Graph API version")
    base = trusted_url(account.url, {GRAPH_HOST}).rstrip("/")
    if base != "https://graph.facebook.com":
        raise ValueError("Unsupported Graph endpoint")
    phone = str(account.phone_id or "")
    if not re.fullmatch(r"[0-9]{1,64}", phone):
        raise ValueError("Invalid account identifier")
    limit = min(int(limit), MAX_BYTES)
    if limit < 1:
        raise ValueError("Invalid media limit")
    deadline = time.monotonic() + TOTAL_SECONDS
    headers = {"Authorization": f"Bearer {account.get_password('token')}"}
    # A 404 from the temporary download URL may indicate expiry. Refresh
    # the metadata exactly once; do not retry other failures blindly.
    for attempt in range(2):
        if time.monotonic() >= deadline:
            raise TimeoutError("Media deadline exceeded")
        with requests.get(f"{base}/{version}/{media_id}/",
                          params={"phone_number_id": phone}, headers=headers,
                          stream=True, allow_redirects=False, timeout=(5, 10)) as info:
            if info.status_code != 200:
                raise ValueError("Media metadata unavailable")
            data = json.loads(read_bounded(info, METADATA_BYTES, deadline))
        if not isinstance(data, dict) or str(data.get("id") or "") != media_id:
            raise ValueError("Media identity mismatch")
        size = data.get("file_size")
        if size is not None and (not str(size).isdecimal() or int(size) > limit):
            raise ValueError("Media exceeds byte limit")
        url = trusted_url(data.get("url"), MEDIA_HOSTS)
        if time.monotonic() >= deadline:
            raise TimeoutError("Media deadline exceeded")
        with requests.get(url, headers=headers, stream=True, allow_redirects=False,
                          timeout=(5, 10)) as response:
            if response.status_code == 404 and attempt == 0:
                continue
            if response.status_code != 200:
                raise ValueError("Media download unavailable")
            content = read_bounded(response, limit, deadline)
            if not content or (size is not None and len(content) != int(size)):
                raise ValueError("Incomplete media")
            if data.get("sha256") and not digest_matches(content, data["sha256"]):
                raise ValueError("Media integrity mismatch")
            return content, data.get("mime_type") or response.headers.get("Content-Type")
    raise ValueError("Media download unavailable")
