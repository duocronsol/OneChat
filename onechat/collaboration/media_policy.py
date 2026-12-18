"""Bounded private attachment validation; generic internal files are download-only."""
import base64
import binascii
import hashlib
import io
import re
import unicodedata
from pathlib import PurePath

MAX_BYTES=4*1024*1024
MAX_ENCODED=4*((MAX_BYTES+2)//3)
EXTENSIONS={
    ".pdf":"application/pdf", ".png":"image/png", ".jpg":"image/jpeg", ".jpeg":"image/jpeg",
    ".webp":"image/webp", ".txt":"text/plain", ".csv":"text/csv",
    ".webm":"audio/webm", ".ogg":"audio/ogg", ".wav":"audio/wav",
    ".m4a":"audio/mp4", ".mp3":"audio/mpeg",
}

def _decode(filename, encoded):
    if not isinstance(filename,str) or not 1<=len(filename)<=120 or filename!=filename.strip() or filename in (".", "..") or "<" in filename or ">" in filename or "/" in filename or chr(92) in filename or any(unicodedata.category(c).startswith("C") for c in filename):
        raise ValueError("Invalid filename.")
    if not isinstance(encoded,str) or not 1<=len(encoded)<=MAX_ENCODED:
        raise ValueError("Attachment exceeds 4 MiB or is empty.")
    try:
        data=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error):
        raise ValueError("Invalid attachment encoding.") from None
    if not 1<=len(data)<=MAX_BYTES:
        raise ValueError("Attachment exceeds 4 MiB or is empty.")
    return data


def validate(filename, encoded, voice_note=False):
    """Existing strict validated media contract used by external integrations."""
    data = _decode(filename, encoded)
    mime = EXTENSIONS.get(PurePath(filename).suffix.lower())
    if not mime or (voice_note and not mime.startswith("audio/")):
        raise ValueError("Unsupported attachment type.")
    return _validate_media(filename, data, mime, voice_note)


def _validate_media(filename, data, mime, voice_note):
    if mime.startswith("image/"):
        from PIL import Image
        expected={"image/png":"PNG","image/jpeg":"JPEG","image/webp":"WEBP"}[mime]
        try:
            with Image.open(io.BytesIO(data)) as image:
                if image.format!=expected or image.width*image.height>16_000_000:
                    raise ValueError("Invalid image.")
                image.verify()
        except Exception:
            raise ValueError("Invalid or oversized image.") from None
    elif mime=="application/pdf":
        if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
            raise ValueError("Invalid PDF.")
    elif mime in ("text/plain","text/csv"):
        try:
            text=data.decode("utf-8-sig")
            if any(ord(c)<32 and c not in "\t\r\n" for c in text):
                raise ValueError()
        except (UnicodeError,ValueError):
            raise ValueError("Only UTF-8 text files are supported.") from None
    else:
        signatures={
            "audio/webm":data.startswith(bytes.fromhex("1a45dfa3")),
            "audio/ogg":data.startswith(b"OggS"),
            "audio/wav":data.startswith(b"RIFF") and data[8:12]==b"WAVE",
            "audio/mp4":data[4:8]==b"ftyp",
            "audio/mpeg":data.startswith(b"ID3") or (len(data)>2 and data[0]==255 and data[1]&224==224),
        }
        if not signatures[mime]:
            raise ValueError("Invalid audio container.")
    return _item(filename, data, mime, voice_note)


def _item(filename, data, mime, voice_note=False):
    return {"filename":filename,"mime":mime,"size_bytes":len(data),"sha256":hashlib.sha256(data).hexdigest(),"voice_note":int(bool(voice_note)),"payload":base64.b64encode(data).decode("ascii")}


def validate_internal(filename, encoded, voice_note=False):
    """Any validly named nonempty file may be shared privately.

    Only validated legacy image/audio containers are eligible for an inline
    preview. Other content is opaque bytes; no extraction, conversion,
    execution or active-content MIME is exposed to clients. Keep recorded
    voice notes strict and leave the WhatsApp validator unchanged.
    """
    data = _decode(filename, encoded)
    mime = EXTENSIONS.get(PurePath(filename).suffix.lower())
    if voice_note:
        if not mime or not mime.startswith("audio/"):
            raise ValueError("Unsupported voice note type.")
        return _validate_media(filename, data, mime, True)
    if mime and mime.startswith(("image/", "audio/")):
        return _validate_media(filename, data, mime, False)
    if mime:
        try:
            return _validate_media(filename, data, mime, False)
        except ValueError:
            # Documents and text with other encodings remain downloadable.
            pass
    return _item(filename, data, "application/octet-stream")
