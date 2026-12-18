"""Strict validation for executable IVR drafts; does not activate call routing."""
import json
import math

from onechat.calling.graph import GraphError, NODE_TYPES, identifier, validate_graph
from onechat.calling.runtime import in_hours
from datetime import datetime, timezone

MAX_BYTES = 128 * 1024


def bounded_int(config, key, low, high, default):
	value = config.get(key, default)
	if type(value) is not int or not low <= value <= high:
		raise GraphError(f"Invalid {key}.")
	return value


def text_value(config, key, limit=2000, required=True):
	value = config.get(key, "")
	if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
		raise GraphError(f"Invalid {key}.")
	return value


def parse_draft(value):
	if not isinstance(value, str) or len(value.encode("utf-8")) > MAX_BYTES:
		raise GraphError("IVR definition is too large.")
	try:
		graph = json.loads(value)
	except (ValueError, RecursionError) as exc:
		raise GraphError("Invalid IVR JSON.") from exc
	if not isinstance(graph, dict) or graph.get("version") != 2:
		raise GraphError("Expected IVR graph version 2.")
	if not isinstance(graph.get("nodes"), list) or not isinstance(graph.get("edges"), list):
		raise GraphError("IVR definition requires nodes and edges.")
	if len(graph["nodes"]) > 200 or len(graph["edges"]) > 1000:
		raise GraphError("IVR definition exceeds graph limits.")
	seen = set()
	for node in graph["nodes"]:
		if not isinstance(node, dict) or not identifier(node.get("id")) or node["id"] in seen:
			raise GraphError("Invalid or duplicate draft node.")
		if not isinstance(node.get("type"), str) or node["type"] not in NODE_TYPES or not isinstance(node.get("config", {}), dict):
			raise GraphError("Invalid draft node configuration.")
		if "position" in node:
			position = node["position"]
			if not isinstance(position, dict) or any(
				type(position.get(axis)) not in (int, float) or not math.isfinite(position[axis]) or abs(position[axis]) > 1e6
				for axis in ("x", "y")
			):
				raise GraphError("Invalid node position.")
		seen.add(node["id"])
	for edge in graph["edges"]:
		if not isinstance(edge, dict) or not identifier(edge.get("from")) or not identifier(edge.get("to")) or edge["from"] not in seen or edge["to"] not in seen:
			raise GraphError("Invalid draft connection.")
		if not isinstance(edge.get("condition", "default"), str):
			raise GraphError("Invalid draft outcome.")
	if graph.get("entry_node") not in (None, "") and (not identifier(graph["entry_node"]) or graph["entry_node"] not in seen):
		raise GraphError("Invalid draft entry.")
	return graph


def parse_graph(value):
	return validate_graph(parse_draft(value))


def validate_publish(graph, team_exists, flow_exists, user_exists=lambda _: False):
	validate_graph(graph)
	for node in graph["nodes"]:
		kind, config = node["type"], node.get("config", {})
		if kind in ("greeting", "menu", "gather"):
			text_value(config, "prompt")
		if kind in ("menu", "gather"):
			bounded_int(config, "timeout", 1, 60, 10)
			bounded_int(config, "retries", 0, 5, 2)
		if kind == "gather":
			bounded_int(config, "digits", 1, 12, 4)
		if kind in ("transfer", "transfer_user"):
			if config.get("assign_on_connect", "keep") not in ("keep", "assign_unowned"):
				raise GraphError("Invalid assignment policy.")
		if kind == "transfer":
			if not team_exists(text_value(config, "team", 140)):
				raise GraphError("Transfer team is unavailable.")
			bounded_int(config, "timeout", 5, 120, 30)
		if kind == "transfer_user":
			if set(config) - {"user", "timeout", "assign_on_connect"} or not user_exists(text_value(config, "user", 140)):
				raise GraphError("Choose a registered and authorized OneChat agent.")
			bounded_int(config, "timeout", 5, 120, 30)
		if kind == "dial_extension":
			if set(config)-{"prompt","timeout","retries","queue_timeout"}:
				raise GraphError("Invalid extension dialing configuration.")
			text_value(config,"prompt")
			bounded_int(config,"timeout",1,60,10)
			bounded_int(config,"retries",0,3,1)
			bounded_int(config,"queue_timeout",5,120,30)
			ports={e.get("condition","default") for e in graph["edges"] if e["from"]==node["id"]}
			if "default" not in ports and not {"max_retries","no_answer"}<=ports:
				raise GraphError("Connect both extension failure paths or a default fallback.")
		if kind == "goto_flow" and not flow_exists(text_value(config, "flow", 140)):
			raise GraphError("Destination flow is unavailable.")
		if kind == "timing":
			in_hours(config, datetime.now(timezone.utc))
		if kind == "hangup":
			text_value(config, "prompt", required=False)
		from onechat.calling.voice_issue import ACTIONS, SELECTOR, validate
		if kind in ACTIONS or kind == SELECTOR:
			validate(kind, config, team_exists, user_exists)
			ports = {e.get("condition", "default") for e in graph["edges"] if e["from"] == node["id"]}
			required = {"existing", "new", "error"} if kind == SELECTOR else {"default", "error"}
			if not required <= ports:
				raise GraphError("Connect every conversation action outcome, including Error.")
		if kind == "continue_flow":
			if set(config) - {"flow", "version"} or not identifier(config.get("flow")):
				raise GraphError("Choose a published chat flow.")
			if "version" in config:
				bounded_int(config, "version", 1, 2**31-1, 1)
		if kind == "continue_chat":
			from onechat.calling.chat_handoff import validate
			validate(config)
		if kind == "http_callback":
			# Only named server-side handlers will be supported; no freeform URLs.
			raise GraphError("HTTP callbacks are not available until an approved handler registry is installed.")
	return graph
