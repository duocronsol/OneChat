"""Shared messaging/calling endpoint proof primitives; no live provider I/O.

The future coordinator must store a challenge privately, lock and consume it
once, rate-limit attempts, authenticate the provider webhook and recheck the
agent/account. Never equate a CRM contact link with ownership proof.
"""
from dataclasses import dataclass
import hashlib
import hmac
import json
import re
import secrets

TOKEN=re.compile(r"[0-9a-f]{64}\Z")
MAX_TTL=300


@dataclass(frozen=True)
class Binding:
    site: str
    account: str
    agent: str
    sender: str

    def __post_init__(self):
        for value in (self.site,self.account,self.agent,self.sender):
            if not isinstance(value,str) or not 1<=len(value)<=256 or any(ord(c)<32 or ord(c)==127 for c in value):
                raise ValueError("Invalid endpoint binding")


@dataclass(frozen=True)
class Challenge:
    binding: Binding
    digest: str
    issued_at: int
    expires_at: int


def digest(binding,token):
    return hashlib.sha256(json.dumps(["onechat-endpoint-proof-v1",binding.site,binding.account,
        binding.agent,binding.sender,token],ensure_ascii=False,separators=(",",":")).encode()).hexdigest()


def issue(binding,now,ttl=MAX_TTL):
    if type(now) is not int or now<0 or type(ttl) is not int or not 1<=ttl<=MAX_TTL:
        raise ValueError("Invalid challenge lifetime")
    token=secrets.token_hex(32)
    return Challenge(binding,digest(binding,token),now,now+ttl),token


def matches(challenge,binding,token,now,*,authenticated_webhook,unused):
    if authenticated_webhook is not True or unused is not True or type(now) is not int or now<0:
        return False
    if challenge.binding!=binding or not challenge.issued_at<=now<challenge.expires_at:
        return False
    return isinstance(token,str) and bool(TOKEN.fullmatch(token)) and hmac.compare_digest(challenge.digest,digest(binding,token))
