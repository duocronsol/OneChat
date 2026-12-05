"""Pure, bounded internal device/signaling validation."""
import hashlib
import hmac
import re

TOKEN=re.compile(r"[a-f0-9]{64}\Z")
MAX_SDP=32768
HEARTBEAT_SECONDS=45
HEARTBEAT_WRITE_SECONDS=5

def claim_digest(token):
    if not isinstance(token,str) or not TOKEN.fullmatch(token):
        raise ValueError("Invalid device claim")
    return hashlib.sha256(token.encode()).hexdigest()

def matches(stored,token):
    try:return bool(stored and hmac.compare_digest(stored,claim_digest(token)))
    except ValueError:return False

def validate_sdp(value):
    if not isinstance(value,str) or not 0<len(value)<=MAX_SDP or not value.startswith("v=0") or "\x00" in value:
        raise ValueError("Invalid audio description")
    lines=value.splitlines()
    media=[line for line in lines if line.startswith("m=")]
    if len(media)!=1 or not media[0].startswith("m=audio ") or "UDP/TLS/RTP/SAVPF" not in media[0]:
        raise ValueError("Only one secure audio stream is supported")
    if not any(line.startswith("a=fingerprint:sha-256 ") for line in lines):
        raise ValueError("Missing media fingerprint")
    if not any(line.startswith("a=candidate:") for line in lines):
        raise ValueError("No ICE candidates")
    return value
