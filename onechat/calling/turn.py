"""Short-lived coturn REST credentials. No static TURN secret reaches browsers."""
import base64
import hashlib
import hmac
import time
import re

TURN_URL = re.compile(r"^turns?:[A-Za-z0-9.\-]+(?::([0-9]{1,5}))?(?:\?transport=(?:udp|tcp))?$")
CALL_TTL=7500
PROBE_TTL=120


def relay_urls(turn):
    if not isinstance(turn,list):
        return []
    urls=[]
    for url in turn[:4]:
        match=TURN_URL.fullmatch(url) if isinstance(url,str) else None
        if match and (not match.group(1) or 1<=int(match.group(1))<=65535) and url not in urls:
            urls.append(url)
    return urls


def relay_configured(turn,secret):
    return bool(isinstance(secret,str) and len(secret.encode())>=32 and relay_urls(turn))


def ice_servers(stun, turn, secret, user, now=None, ttl=CALL_TTL):
    result=[]
    if isinstance(stun,list):
        urls=[url for url in stun[:4] if isinstance(url,str) and url.startswith("stun:")]
        if urls:
            result.append({"urls":urls})
    if not relay_configured(turn,secret):
        return result
    if ttl not in (CALL_TTL,PROBE_TTL):
        raise ValueError("Unsupported relay credential lifetime")
    identity=hashlib.sha256(user.encode()).hexdigest()[:24]
    username=f"{int(time.time() if now is None else now)+ttl}:{identity}"
    credential=base64.b64encode(hmac.new(secret.encode(),username.encode(),hashlib.sha1).digest()).decode()
    result.append({"urls":relay_urls(turn),"username":username,"credential":credential})
    return result


def probe_servers(turn,secret,user,now=None):
    # A separate bounded diagnostic identity; no microphone/call is created.
    return ice_servers([],turn,secret,"probe:"+user,now=now,ttl=PROBE_TTL)
