"""Pure validation for the opt-in native external attachment path."""
import re
from urllib.parse import unquote
from uuid import UUID

from onechat.collaboration import media_policy

# Conservative Cloud API subset. Internal chat media has a different policy.
SEND_TYPES = {
    "application/pdf": "document",
    "image/png": "image",
    "image/jpeg": "image",
    "audio/mp4": "audio",
    "audio/mpeg": "audio",
}
MOBILE_LIMITS = (256 * 1024, media_policy.MAX_BYTES)


def mobile_limit(value):
    if type(value) not in (int, str) or str(value) not in tuple(map(str, MOBILE_LIMITS)):
        raise ValueError("Invalid mobile attachment limit.")
    return int(value)


def request_nonce(value):
    if not isinstance(value, str) or len(value) != 36:
        raise ValueError("Invalid attachment request.")
    try:
        if str(UUID(value)) != value:
            raise ValueError()
    except ValueError:
        raise ValueError("Invalid attachment request.") from None
    return value


def local_attachment_path(path):
    if not isinstance(path, str) or len(path) > 2048:
        return False
    prefix = next((p for p in ("/private/files/", "/files/") if path.startswith(p)), None)
    if not prefix:
        return False
    name = unquote(path[len(prefix):])
    return bool(name and name not in (".", "..") and not re.search(r"[/%\\?#\x00-\x1f\x7f]", name))


def prepare(filename, encoded, caption, voice_note=False):
    if not isinstance(caption, str) or len(caption) > 1024:
        raise ValueError("WhatsApp captions are limited to 1024 characters.")
    item = media_policy.validate(filename, encoded, voice_note)
    kind = SEND_TYPES.get(item["mime"])
    if not kind:
        raise ValueError("Choose a PDF, PNG, JPEG, M4A or MP3 for WhatsApp.")
    if kind == "audio" and caption.strip():
        raise ValueError("Send audio without a caption. Send text separately.")
    return item, kind
