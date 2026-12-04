"""Transport-independent one-to-one lifecycle, with no provider or Frappe dependency."""
from datetime import timedelta

RING_SECONDS = 35
CONNECT_SECONDS = 25
ACTIVE = ("Ringing", "Connecting", "Connected")
FINAL = ("Rejected", "Cancelled", "Missed", "Failed", "Completed")


class StateError(ValueError):
    pass


# A peer accepting an invitation does not establish media. Only an adapter
# confirming actual media may transition Connecting to Connected.
TRANSITIONS = {
    ("Ringing", "accept", "callee"): "Connecting",
    ("Ringing", "reject", "callee"): "Rejected",
    ("Ringing", "cancel", "caller"): "Cancelled",
    ("Ringing", "expire", "service"): "Missed",
    ("Connecting", "hangup", "caller"): "Cancelled",
    ("Connecting", "hangup", "callee"): "Cancelled",
    ("Connecting", "media_connected", "service"): "Connected",
    ("Connecting", "expire", "service"): "Failed",
    ("Connecting", "media_failed", "service"): "Failed",
    ("Connected", "hangup", "caller"): "Completed",
    ("Connected", "hangup", "callee"): "Completed",
    ("Connected", "media_failed", "service"): "Failed",
}


def phase_deadline(status, now):
    seconds = {"Ringing": RING_SECONDS, "Connecting": CONNECT_SECONDS}.get(status)
    return now + timedelta(seconds=seconds) if seconds else None


def advance(status, action, role, now, deadline=None):
    """Return changed fields only; no mutation on invalid or replayed commands."""
    if status in FINAL:
        return {}
    if deadline is not None and now >= deadline:
        # A late answer/media confirmation cannot revive an expired invitation.
        if status not in ("Ringing", "Connecting"):
            raise StateError("Invalid phase deadline")
        return {"status": "Missed" if status == "Ringing" else "Failed",
                "deadline": None, "ended_at": now}
    if action == "expire":
        return {}
    target = TRANSITIONS.get((status, action, role))
    if target is None:
        raise StateError("Invalid call transition")
    changes = {"status": target, "deadline": phase_deadline(target, now)}
    if target == "Connecting":
        changes["accepted_at"] = now
    elif target == "Connected":
        changes["connected_at"] = now
    elif target in FINAL:
        changes["ended_at"] = now
    return changes
