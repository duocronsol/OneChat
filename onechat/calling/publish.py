"""Strict validation for executable IVR drafts; does not activate call routing."""
import json

from onechat.calling.graph import GraphError, validate_graph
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


def parse_graph(value):
	if not isinstance(value, str) or len(value.encode("utf-8")) > MAX_BYTES:
		raise GraphError("IVR definition is too large.")
	try:
		graph = json.loads(value)
	except (ValueError, RecursionError) as exc:
		raise GraphError("Invalid IVR JSON.") from exc
	return validate_graph(graph)


def validate_publish(graph, team_exists, flow_exists):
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
		if kind == "transfer":
			if not team_exists(text_value(config, "team", 140)):
				raise GraphError("Transfer team is unavailable.")
			bounded_int(config, "timeout", 5, 120, 30)
		if kind == "goto_flow" and not flow_exists(text_value(config, "flow", 140)):
			raise GraphError("Destination flow is unavailable.")
		if kind == "timing":
			in_hours(config, datetime.now(timezone.utc))
		if kind == "hangup":
			text_value(config, "prompt", required=False)
		if kind == "http_callback":
			# Only named server-side handlers will be supported; no freeform URLs.
			raise GraphError("HTTP callbacks are not available until an approved handler registry is installed.")
	return graph
