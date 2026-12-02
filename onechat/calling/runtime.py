"""Transport-independent IVR interpreter. No media or network operations here."""
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from onechat.calling.graph import GraphError, validate_graph

MAX_STEPS = 100
MAX_JUMPS = 8


def in_hours(config, now):
	"""Evaluate a local weekly schedule; overnight windows belong to their start day."""
	if now.tzinfo is None:
		raise GraphError("A timezone-aware clock is required.")
	try:
		local = now.astimezone(ZoneInfo(config["timezone"]))
		start, end = (datetime.strptime(config[key], "%H:%M").time() for key in ("start", "end"))
		days = config["days"]
		if not isinstance(days, list) or not days or any(type(day) is not int or not 0 <= day <= 6 for day in days):
			raise ValueError("days")
	except (KeyError, TypeError, ValueError, ZoneInfoNotFoundError) as exc:
		raise GraphError("Invalid timing configuration.") from exc
	if start == end:
		raise GraphError("Timing window must have a nonzero duration.")
	clock = local.time()
	if start < end:
		return local.weekday() in days and start <= clock < end
	return (local.weekday() in days and clock >= start) or ((local.weekday() - 1) % 7 in days and clock < end)


class Interpreter:
	"""One instance per call. Effects must be handled by a trusted transport.

	next_effect() is idempotent while waiting. advance() accepts only the
	outcome vocabulary for the current effect. No keypad value is stored in
	the interpreter or returned in its trace.
	"""

	def __init__(self, graph, clock, resolve_flow=None, on_route=None):
		self.clock = clock
		self.resolve_flow = resolve_flow
		self.on_route = on_route or (lambda kind, node: None)
		self.steps = 0
		self.jumps = 0
		self.finished = False
		self.pending = None
		self._load(graph)

	def _load(self, graph):
		validate_graph(graph)
		self.nodes = {node["id"]: node for node in graph["nodes"]}
		self.edges = {(edge["from"], edge.get("condition", "default")): edge["to"] for edge in graph["edges"]}
		self.current = graph["entry_node"]

	def _stop(self, reason):
		self.finished = True
		self.pending = {"type": "hangup", "reason": reason, "config": {}}
		return self.pending

	def next_effect(self):
		if self.pending is not None:
			return self.pending
		if self.finished:
			return None
		while not self.finished:
			if self.steps >= MAX_STEPS:
				return self._stop("step_limit")
			self.steps += 1
			node = self.nodes[self.current]
			kind, config = node["type"], node.get("config", {})
			if kind == "timing":
				self.on_route(kind, self.current)
				outcome = "in_hours" if in_hours(config, self.clock()) else "out_of_hours"
				self._transition(outcome)
				if self.finished:
					return self.pending
				continue
			if kind == "goto_flow":
				self.on_route(kind, self.current)
				if not self.resolve_flow or self.jumps >= MAX_JUMPS:
					return self._stop("flow_jump_limit")
				self.jumps += 1
				target = self.resolve_flow(config.get("flow"))
				if not target:
					return self._stop("flow_unavailable")
				self._load(target)
				continue
			self.pending = {"type": kind, "node": self.current, "config": dict(config)}
			return self.pending

	def _transition(self, outcome):
		target = self.edges.get((self.current, outcome)) or self.edges.get((self.current, "default"))
		if target is None:
			self._stop("no_continuation")
		else:
			self.current = target

	def advance(self, outcome="default"):
		if self.pending is None:
			raise GraphError("No effect is waiting for an outcome.")
		kind = self.pending["type"]
		if kind == "hangup":
			self.finished = True
			self.pending = None
			return
		from onechat.calling.graph import DIGITS, OUTPUTS

		digit = isinstance(outcome, str) and outcome.startswith("digit:") and outcome[6:] in DIGITS
		if not isinstance(outcome, str) or (outcome not in OUTPUTS[kind] and not (kind == "menu" and digit)):
			raise GraphError("Invalid effect outcome.")
		self.pending = None
		self._transition(outcome)
