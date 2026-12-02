"""Native OneChat canvas to bounded voice runtime adapter.

The native graph is the authoritative definition. This compiler is deliberately
strict: unsupported cross-channel effects must never be silently skipped.
"""
import json
from onechat.calling.graph import GraphError, identifier, DIGITS
from onechat.calling.publish import validate_publish, MAX_BYTES

TRIGGER = "incoming_call_trigger"
TRIGGER_TYPE = "WhatsApp Call"
FLOW = "OneChat Flow"
VOICE_TYPES = {
	"voice_speak": "greeting",
	"voice_menu": "menu",
	"voice_gather": "gather",
	"voice_hours": "timing",
	"voice_transfer": "transfer",
	"voice_hangup": "hangup",
}
REVERSE = {kind: node for node, kind in VOICE_TYPES.items()}
CONFIG_KEYS = {
	"greeting": {"prompt"}, "hangup": {"prompt"},
	"menu": {"prompt", "keys", "timeout", "retries"},
	"gather": {"prompt", "digits", "timeout", "retries"},
	"timing": {"timezone", "start", "end", "days"},
	"transfer": {"team", "timeout"},
}
# Reserve the prefix so future, not-yet-executable steps fail closed.
def node_kind(node):
	if not isinstance(node, dict):
		return ""
	data = node.get("data")
	return (data.get("nodeType") if isinstance(data, dict) else None) or node.get("type") or ""


def contains_voice(graph):
	if isinstance(graph, str):
		try:
			graph = json.loads(graph)
		except (ValueError, RecursionError):
			return False
	return isinstance(graph, dict) and isinstance(graph.get("nodes"), list) and any(
		isinstance(kind := node_kind(n), str) and (kind == TRIGGER or kind.startswith("voice_"))
		for n in graph["nodes"])


def native_graph(raw):
	if isinstance(raw, str):
		if len(raw.encode()) > MAX_BYTES:
			raise GraphError("Voice flow exceeds size limit.")
		try:
			raw = json.loads(raw)
		except (ValueError, RecursionError) as exc:
			raise GraphError("Invalid native flow JSON.") from exc
	if not isinstance(raw, dict):
		raise GraphError("Invalid native flow.")
	try:
		if len(json.dumps(raw, allow_nan=False).encode()) > MAX_BYTES:
			raise GraphError("Voice flow exceeds size limit.")
	except (ValueError, TypeError, RecursionError) as exc:
		raise GraphError("Invalid or oversized native flow.") from exc
	nodes, edges = raw.get("nodes"), raw.get("edges")
	if not isinstance(nodes, list) or not 2 <= len(nodes) <= 201 or not isinstance(edges, list) or len(edges) > 1001:
		raise GraphError("Voice flow needs a trigger and 1–200 steps.")
	return nodes, edges


def config_of(node, kind):
	data = node.get("data")
	cfg = data.get("config", {}) if isinstance(data, dict) else {}
	if not isinstance(cfg, dict):
		raise GraphError("Invalid voice step configuration.")
	cfg = dict(cfg)
	if set(cfg) - CONFIG_KEYS.get(kind, set()):
		raise GraphError("Unsupported voice step configuration.")
	if kind == "timing":
		days = cfg.get("days")
		if isinstance(days, str):
			try:
				cfg["days"] = [int(day.strip()) for day in days.split(",")]
			except ValueError as exc:
				raise GraphError("Days must be comma-separated numbers, Monday=0 to Sunday=6.") from exc
	# This setting is for the visual handles only; runtime never stores digits.
	if kind == "menu":
		keys = cfg.pop("keys", "12")
		if not isinstance(keys, str) or not keys or any(d not in DIGITS for d in keys) or len(set(keys)) != len(keys):
			raise GraphError("Enter unique keypad keys (0–9, *, #).")
	return cfg


def compile_voice(raw, team_exists):
	nodes, edges = native_graph(raw)
	by_id, triggers, compiled = {}, [], []
	for node in nodes:
		if not isinstance(node, dict) or not identifier(node.get("id")) or node["id"] in by_id:
			raise GraphError("Invalid or duplicate native node ID.")
		key, kind = node["id"], node_kind(node)
		if not isinstance(kind, str):
			raise GraphError("Invalid native step type.")
		by_id[key] = kind
		if kind == TRIGGER:
			if config_of(node, ""):
				raise GraphError("The incoming-call trigger has no configurable effects.")
			triggers.append(key)
		elif kind in VOICE_TYPES:
			cfg = config_of(node, VOICE_TYPES[kind])
			if isinstance(cfg.get("prompt"), str) and ("{{" in cfg["prompt"] or "}}" in cfg["prompt"]):
				raise GraphError("Dynamic speech variables are not enabled yet.")
			compiled.append({"id": key, "type": VOICE_TYPES[kind], "config": cfg})
		else:
			raise GraphError("This step is not available in a live voice flow: " + kind)
	if len(triggers) != 1:
		raise GraphError("A voice flow needs exactly one incoming-call trigger.")
	trigger = triggers[0]
	entries, outputs = [], []
	menus = {n["id"]: n for n in nodes if node_kind(n) == "voice_menu"}
	for edge in edges:
		if not isinstance(edge, dict):
			raise GraphError("Invalid voice connection.")
		source, target = edge.get("source"), edge.get("target")
		if not identifier(source) or not identifier(target) or source not in by_id or target not in by_id or target == trigger:
			raise GraphError("Invalid voice connection endpoints.")
		if edge.get("data") and (not isinstance(edge["data"], dict) or edge["data"].get("condition")):
			raise GraphError("Use named voice outcomes instead of expression conditions.")
		handle = edge.get("sourceHandle") or "default"
		if not isinstance(handle, str):
			raise GraphError("Invalid voice outcome.")
		if source == trigger:
			if handle != "default":
				raise GraphError("The call trigger has one continuation.")
			entries.append(target)
			continue
		if source in menus and handle.startswith("digit:"):
			keys = (menus[source].get("data") or {}).get("config", {}).get("keys", "12")
			if handle[6:] not in keys:
				raise GraphError("A connected keypad key is not configured.")
		if by_id[source] == "voice_transfer" and handle not in ("no_answer", "default"):
			raise GraphError("A claimed call belongs to the agent; only no-answer paths can continue.")
		outputs.append({"from": source, "to": target, "condition": handle})
	if len(entries) != 1:
		raise GraphError("Connect the incoming call trigger to exactly one step.")
	graph = {"version": 2, "entry_node": entries[0], "nodes": compiled, "edges": outputs}
	return validate_publish(graph, team_exists, lambda _: False)


def validate_native(raw, trigger_type, team_exists):
	voice = contains_voice(raw)
	if voice or trigger_type == TRIGGER_TYPE:
		if trigger_type != TRIGGER_TYPE:
			raise GraphError("Voice steps require an incoming-call trigger; mixed-channel execution is not enabled yet.")
		return compile_voice(raw, team_exists)
	return None


def import_legacy(graph):
	"""Convert a standalone published/draft definition to native canvas nodes.

	No activation, mapping change, writes or loss of legacy revisions.
	"""
	validate_publish(graph, lambda _: True, lambda _: True)
	ids = {node["id"] for node in graph["nodes"]}
	trigger = "incoming-call"
	while trigger in ids:
		trigger += "-start"
	nodes = [{"id": trigger, "type": "custom", "position": {"x": 0, "y": -180},
		"data": {"nodeType": TRIGGER, "label": "Customer makes a call", "config": {}}}]
	edges = [{"id": "voice-start", "source": trigger, "target": graph["entry_node"], "sourceHandle": None}]
	for i, node in enumerate(graph["nodes"]):
		kind = node["type"]
		if kind not in REVERSE:
			raise GraphError("Legacy flow contains an unsupported step: " + kind)
		cfg = dict(node.get("config") or {})
		if kind == "menu":
			keys = "".join(e["condition"][6:] for e in graph["edges"] if e["from"] == node["id"] and e.get("condition", "").startswith("digit:"))
			cfg["keys"] = keys or "12"
		if kind == "timing":
			cfg["days"] = ",".join(map(str, cfg["days"]))
		pos = node.get("position") or {"x": 0, "y": i*180}
		nodes.append({"id": node["id"], "type": "custom", "position": pos,
			"data": {"nodeType": REVERSE[kind], "config": cfg}})
	for i, edge in enumerate(graph["edges"]):
		edges.append({"id": "voice-edge-"+str(i), "source": edge["from"], "target": edge["to"], "sourceHandle": edge.get("condition", "default")})
	return {"nodes": nodes, "edges": edges}


def configured_native(account):
	import frappe
	mapping = frappe.conf.get("onechat_voice_native_flows") or {}
	return mapping.get(account) if isinstance(mapping, dict) else None


def frozen_native(account, name, team_allowed):
	import frappe
	row = frappe.db.get_value(FLOW, name, ["is_active", "trigger_type", "graph_json", "published_version"], as_dict=True)
	if not row or not row.is_active or row.trigger_type != TRIGGER_TYPE or not row.published_version:
		raise GraphError("Published native voice flow is unavailable.")
	version = int(row.published_version)
	revision = frappe.db.get_value("Automation Flow Version", {"flow": name, "version": version},
		["graph_json", "trigger_type"], as_dict=True)
	if not revision or revision.trigger_type != TRIGGER_TYPE or revision.graph_json != row.graph_json:
		raise GraphError("Native voice publication does not match its archived version.")
	graph = compile_voice(revision.graph_json, lambda team: team_allowed(account, team))
	graph["published_version"] = version
	return graph


def require_deletable(name):
	"""Preserve archived native voice definitions and explicit routing targets."""
	import frappe
	mapping = frappe.conf.get("onechat_voice_native_flows") or {}
	if (isinstance(mapping, dict) and name in mapping.values()) or frappe.db.exists(
		"Automation Flow Version", {"flow": name, "trigger_type": TRIGGER_TYPE}):
		frappe.throw("Deactivate or unmap this voice flow instead of deleting its publication history.")
