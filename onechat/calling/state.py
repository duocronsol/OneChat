"""Monotonic call lifecycle and deterministic queue ordering.

The future coordinator persists transitions under a per-call lock and
owns actual agent reservation. This module does not reserve or dial agents.
"""
from dataclasses import dataclass


TERMINAL = frozenset({"Completed", "Missed", "Rejected", "Failed"})
NEXT = {
	"Ringing": {"Media connected": "IVR", "Agent connected": "Connected", "Rejected": "Rejected", "Ended": "Missed", "Failed": "Failed"},
	"IVR": {"Queue entered": "Queued", "Agent connected": "Connected", "Ended": "Completed", "Failed": "Failed"},
	"Queued": {"Agent connected": "Connected", "Ended": "Missed", "Failed": "Failed"},
	"Connected": {"Hold": "Held", "Transfer": "Queued", "Ended": "Completed", "Failed": "Failed"},
	"Held": {"Resume": "Connected", "Transfer": "Queued", "Ended": "Completed", "Failed": "Failed"},
}


def transition(current, event):
	if current in TERMINAL:
		return current
	if current not in NEXT:
		raise ValueError("Unknown call state.")
	return NEXT[current].get(event, current)


@dataclass(frozen=True)
class Candidate:
	user: str
	available: bool
	active_calls: int
	capacity: int
	last_assigned: int = 0


def queue_order(candidates, preferred=None):
	"""Candidates must already be scoped to the account and authorized team."""
	available = [
		agent for agent in candidates if agent.user and agent.available and 0 <= agent.active_calls < agent.capacity
	]
	available.sort(key=lambda agent: (agent.user != preferred, agent.active_calls, agent.last_assigned, agent.user))
	return list(dict.fromkeys(agent.user for agent in available))
