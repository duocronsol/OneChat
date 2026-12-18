"""Offline IVR rehearsal: no network, media, customer data or writes."""
import json
from datetime import datetime, timezone
from onechat.calling.graph import GraphError, DIGITS
from onechat.calling.runtime import Interpreter
from onechat.calling.publish import validate_publish


def clock_value(value=None):
	if value is None or value == "":
		return datetime.now(timezone.utc)
	if not isinstance(value, str) or len(value) > 40:
		raise GraphError("Invalid simulation clock.")
	try:
		result = datetime.fromisoformat(value.replace("Z", "+00:00"))
	except ValueError as exc:
		raise GraphError("Invalid simulation clock.") from exc
	if result.tzinfo is None:
		raise GraphError("Simulation clock needs a time zone.")
	return result


def parse_outcomes(value):
	if not isinstance(value, str) or len(value.encode()) > 4096:
		raise GraphError("Invalid simulation inputs.")
	try:
		items = json.loads(value)
	except (ValueError, RecursionError) as exc:
		raise GraphError("Invalid simulation inputs.") from exc
	if not isinstance(items, list) or len(items) > 100 or any(not isinstance(item, str) or len(item) > 32 for item in items):
		raise GraphError("Invalid simulation inputs.")
	return items


def simulate_graph(graph, outcomes, now, resolve, team_exists, user_exists=lambda _: False):
	"""Consume explicit synthetic outcomes; pause when a decision is needed."""
	cache = {}
	def linked(name):
		if name not in cache:
			target = resolve(name)
			if target is None:
				raise GraphError("Destination flow unavailable.")
			cache[name] = validate_publish(target, team_exists, lambda _: True, user_exists)
		return cache[name]
	validate_publish(graph, team_exists, lambda _: True, user_exists)
	trace, index = [], 0
	engine = Interpreter(graph, lambda: now, linked, lambda kind, node: trace.append({"node": node, "type": kind}))
	while True:
		effect = engine.next_effect()
		if not effect:
			return {"status": "ended", "trace": trace}
		kind = effect["type"]
		row = {"node": effect.get("node"), "type": kind}
		trace.append(row)
		from onechat.calling.voice_issue import ACTIONS, SELECTOR
		if kind in ACTIONS or kind == SELECTOR:
			options = ["existing", "new", "error"] if kind == SELECTOR else ["default", "error"]
			if index == len(outcomes):
				return {"status": "waiting", "options": options, "trace": trace}
			choice = outcomes[index]
			index += 1
			if choice not in options:
				raise GraphError("Invalid conversation action outcome.")
			engine.advance(choice)
			continue
		if kind in ("continue_chat", "continue_flow"):
			if index == len(outcomes):
				return {"status":"waiting","options":["confirm_chat","decline_chat","no_input"],"trace":trace}
			choice = outcomes[index]
			if choice not in ("confirm_chat","decline_chat","no_input"):
				raise GraphError("Invalid chat handoff outcome.")
			return {"status":"chat_requested" if choice == "confirm_chat" else "ended","trace":trace}
		if kind == "hangup":
			reason = effect.get("reason")
			return {"status": "limited" if reason else "ended", "reason": reason, "trace": trace}
		if kind == "greeting":
			engine.advance()
			continue
		if kind not in ("menu", "gather", "transfer", "transfer_user", "dial_extension"):
			raise GraphError("Unsupported simulation step.")
		# Match the real runner: unknown menu digits fall through only if
		# a default edge exists; a claimed transfer terminates IVR ownership.
		if kind == "menu":
			options = sorted({"digit:" + digit for digit in DIGITS if
				(engine.current, "digit:" + digit) in engine.edges or (engine.current, "default") in engine.edges} | {"max_retries"})
		elif kind == "gather":
			options = ["default", "max_retries"]
		elif kind=="dial_extension":
			options=["completed","no_answer","max_retries"]
		else:
			options = ["completed", "no_answer"]
		if index == len(outcomes):
			return {"status": "waiting", "options": options, "trace": trace}
		value = outcomes[index]
		index += 1
		if value not in options:
			raise GraphError("Invalid simulation outcome for " + kind + ".")
		if kind in ("transfer", "transfer_user", "dial_extension") and value == "completed":
			return {"status": "handed_off", "trace": trace}
		engine.advance(value)
