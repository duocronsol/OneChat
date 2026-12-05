"""Pure candidate-leg arbitration contract for a future durable coordinator.

Call under a parent session/participant lock, persist changes before side
effects, then dispatch idempotently. A provider answer is not media readiness.
This module cannot place or connect calls.
"""
from dataclasses import dataclass, replace

ENDPOINTS = ("system", "whatsapp")


@dataclass(frozen=True)
class Race:
    offered: tuple
    winner: str = ""
    closed: bool = False

    def __post_init__(self):
        if not self.offered or len(set(self.offered)) != len(self.offered) or any(x not in ENDPOINTS for x in self.offered):
            raise ValueError("Invalid candidate endpoints")
        if self.winner and self.winner not in self.offered:
            raise ValueError("Invalid winner")

    def claim(self, endpoint, *, authenticated, media_ready):
        if endpoint not in self.offered:
            raise ValueError("Unknown candidate")
        if self.closed or authenticated is not True or media_ready is not True:
            return self, False, ()
        if self.winner:
            return self, self.winner == endpoint, ()
        return replace(self, winner=endpoint), True, tuple(x for x in self.offered if x != endpoint)

    def close(self):
        if self.closed:
            return self, ()
        return replace(self, closed=True), self.offered


@dataclass(frozen=True)
class Handoff:
    """Make-before-break. The old endpoint remains live until commit."""
    source: str
    target: str
    status: str = "pending"

    def __post_init__(self):
        if self.source not in ENDPOINTS or self.target not in ENDPOINTS or self.source == self.target:
            raise ValueError("Invalid handoff endpoints")
        if self.status not in ("pending", "committed", "aborted"):
            raise ValueError("Invalid handoff state")

    @property
    def active_endpoint(self):
        return self.target if self.status == "committed" else self.source

    def commit(self, *, authenticated, media_ready, authorized):
        if self.status != "pending" or not all(x is True for x in (authenticated, media_ready, authorized)):
            return self, ()
        return replace(self, status="committed"), (self.source,)

    def abort(self):
        if self.status != "pending":
            return self, ()
        return replace(self, status="aborted"), (self.target,)
