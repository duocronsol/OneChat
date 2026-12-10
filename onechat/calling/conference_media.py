"""Narrow signed private conference media contract (no public endpoint)."""
import re
from onechat.calling.signaling import SignalError

ACCOUNT = "onechat-conference"
ROOM = re.compile(r"[a-f0-9]{64}\Z")
CANDIDATE = re.compile(r"[a-f0-9]{32}\Z")
ACTIONS = frozenset(("activate", "mute", "unmute", "hold", "resume"))
OPS = frozenset(("reserve", "offer", "status", "heartbeat", "remove", "command", "close"))


def validate_fields(op, fields):
    if not isinstance(op, str) or not op.startswith("conference_") or op[11:] not in OPS or not isinstance(fields, dict):
        raise SignalError("Invalid conference media request.")
    action = op[11:]
    expected = set() if action == "close" else {"candidate", "revision", "action"} if action == "command" else {"candidate"}
    if set(fields) != expected:
        raise SignalError("Invalid conference media scope.")
    if "candidate" in fields and (not isinstance(fields["candidate"], str) or not CANDIDATE.fullmatch(fields["candidate"])):
        raise SignalError("Invalid conference candidate.")
    if action == "command" and (fields["action"] not in ACTIONS or type(fields["revision"]) is not int or not 1 <= fields["revision"] <= 10000):
        raise SignalError("Invalid conference media command.")
    return dict(fields)


def control(room, op, candidate=None, *, sdp=None, revision=None, action=None):
    import frappe
    from onechat.calling.client import request_voice
    if not isinstance(room, str) or not ROOM.fullmatch(room) or op not in OPS:
        raise SignalError("Invalid conference media scope.")
    fields = {} if op == "close" else {"candidate": candidate}
    if op == "command":
        fields.update(revision=revision, action=action)
    if (op == "offer") != (sdp is not None):
        raise SignalError("Invalid conference description.")
    return request_voice(frappe.local.site, ACCOUNT, room, "conference_"+op, sdp, conference=fields)


def available():
    import frappe
    from onechat.calling.client import request_voice
    try:
        return request_voice(frappe.local.site, "configuration-test", "conference-capabilities", "capabilities").get("conference_pilot") is True
    except SignalError:
        return False
