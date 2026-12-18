"""Compile the native OneChat Flow canvas to a bounded voice graph.

The native flow is the source of truth. A separate voice interpreter owns media
and timeouts; unsupported cross-channel paths fail closed until a durable
conversation continuation contract exists. Legacy IVR definitions stay intact.
"""
import json

from onechat.calling.graph import GraphError, identifier, NODE_TYPES
from onechat.calling.publish import MAX_BYTES, parse_draft, validate_publish

TRIGGER = "voice_call_trigger"
TRIGGER_TYPE = "WhatsApp Call"
FLOW = "OneChat Flow"
PREFIX = "native:"
KINDS = {
    "voice_greeting": "greeting",
    "voice_menu": "menu",
    "voice_gather": "gather",
    "voice_timing": "timing",
    "voice_transfer": "transfer",
    "voice_transfer_user": "transfer_user",
    "voice_dial_extension": "dial_extension",
    "voice_hangup": "hangup",
    "voice_continue_chat": "continue_chat",
    "voice_continue_flow": "continue_flow",
    "voice_issue_create": "issue_create",
    "voice_issue_select": "issue_select",
    "voice_issue_subject": "issue_subject",
    "voice_issue_assign": "issue_assign",
    "voice_issue_split": "issue_split",
    "voice_issue_link": "issue_link",
    "voice_issue_resolve": "issue_resolve",
    "voice_issue_selection": "issue_selection",
    "voice_jump": "goto_flow",
    "voice_legacy_jump": "goto_flow",
    "voice_legacy_callback": "http_callback",
}
REVERSE = {kind: node for node, kind in KINDS.items()}
REVERSE["goto_flow"] = "voice_legacy_jump"
REVERSE["http_callback"] = "voice_legacy_callback"


def kind(node):
    return (node.get("data") or {}).get("nodeType") or node.get("type")


def config(node):
    return (node.get("data") or {}).get("config") or {}


def has_voice(graph):
    if isinstance(graph, str):
        try:
            graph = json.loads(graph)
        except (ValueError, RecursionError):
            return False
    if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list):
        return False
    return any(isinstance(node, dict) and isinstance(node.get("data") or {}, dict)
        and str(kind(node)).startswith("voice_") for node in graph["nodes"])


def native_ref(name):
    if not identifier(name) or len(name) > 133:
        raise GraphError("Invalid native voice flow name.")
    return PREFIX + name


def split_ref(ref):
    return (FLOW, ref[len(PREFIX):]) if ref.startswith(PREFIX) else ("OneChat IVR Flow", ref)


def compile_graph(graph, team_exists, flow_exists, account=None, user_exists=lambda _: False):
    if isinstance(graph, str):
        if len(graph.encode()) > MAX_BYTES:
            raise GraphError("Voice canvas exceeds size limit.")
        try:
            graph = json.loads(graph)
        except (ValueError, RecursionError) as exc:
            raise GraphError("Invalid voice canvas JSON.") from exc
    if not isinstance(graph, dict):
        raise GraphError("Invalid voice canvas.")
    nodes, edges = graph.get("nodes"), graph.get("edges")
    if not isinstance(nodes, list) or not 2 <= len(nodes) <= 201 or not isinstance(edges, list) or len(edges) > 1001:
        raise GraphError("A voice canvas needs a trigger and up to 200 steps.")
    by_id = {}
    triggers = []
    voice_nodes = []
    for node in nodes:
        if not isinstance(node, dict) or not identifier(node.get("id")) or node["id"] in by_id:
            raise GraphError("Voice canvas node IDs must be unique.")
        data = node.get("data") or {}
        if not isinstance(data, dict) or not isinstance(data.get("config", {}), dict):
            raise GraphError("Invalid voice step configuration.")
        key, node_kind = node["id"], kind(node)
        by_id[key] = node
        if node_kind == TRIGGER:
            triggers.append(node)
            continue
        if not isinstance(node_kind, str) or node_kind not in KINDS:
            raise GraphError("Mixed chat and voice execution is not available yet. Use an incoming call trigger and Voice & IVR steps only.")
        cfg = dict(config(node))
        if isinstance(cfg.get("prompt"), str) and ("{{" in cfg["prompt"] or "}}" in cfg["prompt"]):
            raise GraphError("Dynamic speech variables are not enabled yet.")
        if node_kind == "voice_menu" and "keys" in cfg:
            keys = cfg["keys"]
            if not isinstance(keys, str) or any(k not in "0123456789*#" for k in keys) or len(set(keys)) != len(keys):
                raise GraphError("Visible keys must be unique keypad keys.")
        if node_kind == "voice_continue_flow" and set(cfg) != {"flow"}:
            raise GraphError("Choose a published chat flow.")
        if node_kind == "voice_jump":
            cfg["flow"] = native_ref(cfg.get("flow"))
        if node_kind == "voice_legacy_jump":
            raise GraphError("Legacy IVR routing is retired. Import the target and select a native flow.")
        voice_nodes.append({"id": key, "type": KINDS[node_kind], "config": cfg})
    if len(triggers) != 1:
        raise GraphError("Exactly one incoming WhatsApp call trigger is required.")
    trigger = triggers[0]
    trigger_id = trigger["id"]
    trigger_account = config(trigger).get("account")
    if config(trigger).get("entry_mode", "incoming") not in ("incoming", "linked"):
        raise GraphError("Invalid voice trigger entry mode.")
    if trigger_account and not identifier(trigger_account):
        raise GraphError("Invalid WhatsApp account.")
    if account and trigger_account and account != trigger_account:
        raise GraphError("Voice flow is not configured for this account.")
    compiled_edges, entries = [], []
    for edge in edges:
        if not isinstance(edge, dict) or not identifier(edge.get("source")) or not identifier(edge.get("target")):
            raise GraphError("Invalid voice connection.")
        source, target = edge["source"], edge["target"]
        if source not in by_id or target not in by_id or target == trigger_id:
            raise GraphError("Invalid voice connection endpoints.")
        if not isinstance(edge.get("data") or {}, dict) or (edge.get("data") or {}).get("condition"):
            raise GraphError("Use explicit voice outcome ports, not arbitrary edge expressions.")
        handle = edge.get("sourceHandle") or "default"
        if source == trigger_id:
            if handle != "default":
                raise GraphError("Incoming call trigger has one output.")
            entries.append(target)
        else:
            source_kind = kind(by_id[source])
            if source_kind in ("voice_transfer", "voice_transfer_user") and handle not in ("no_answer", "default"):
                raise GraphError("Agent claim ends IVR ownership. Only No answer can continue after a team transfer.")
            if source_kind == "voice_menu" and isinstance(handle, str) and handle.startswith("digit:"):
                keys = config(by_id[source]).get("keys")
                if keys is not None and (not isinstance(keys, str) or handle[6:] not in keys):
                    raise GraphError("A connected keypad path is not listed in Visible keys.")
            compiled_edges.append({"from": source, "to": target, "condition": handle})
    if len(entries) != 1:
        raise GraphError("Connect the incoming call trigger to exactly one first step.")
    compiled = {"version": 2, "entry_node": entries[0], "nodes": voice_nodes, "edges": compiled_edges}
    # Enforce the same serialization and size restrictions as legacy IVR.
    compiled = parse_draft(json.dumps(compiled))
    return validate_publish(compiled, team_exists, flow_exists, user_exists)


def validate_native(graph, account=None, *, runtime=False):
    import frappe

    def flow_exists(ref):
        doctype, name = split_ref(ref)
        if doctype == FLOW:
            return bool(frappe.db.get_value(FLOW, {"name": name, "is_active": 1, "trigger_type": TRIGGER_TYPE}, "published_version"))
        return False

    from onechat.calling.direct_agent import registered
    result = compile_graph(graph, lambda team: bool(frappe.db.exists("OneChat Team", team)), flow_exists, account,
        user_exists=(lambda _: True) if runtime else lambda user: registered(user, account))
    from onechat.automation import composition
    for node in result["nodes"]:
        if node["type"] == "continue_flow":
            cfg = node["config"]
            _row, _rev, version, entry = composition.published(cfg["flow"])
            if not composition.allowed_entry(entry) or (account and not composition.compatible(entry, "WhatsApp", account)):
                raise GraphError("Chat destination entry is not compatible with the calling account.")
            # Pin the archived version before provider acceptance.
            cfg["version"] = version
    return result


def import_graph(definition):
    """Lossless copy of a legacy graph, excluding publication and activation."""
    graph = parse_draft(definition)
    if not graph.get("entry_node"):
        raise GraphError("Legacy IVR needs an entry before import.")
    keys = {node["id"] for node in graph["nodes"]}
    trigger = "incoming-call"
    while trigger in keys:
        trigger += "-1"
    entry = next(node for node in graph["nodes"] if node["id"] == graph["entry_node"])
    position = entry.get("position") or {"x": 0, "y": 160}
    nodes = [{"id": trigger, "type": "custom", "position": {"x": position["x"], "y": position["y"] - 180},
        "data": {"nodeType": TRIGGER, "label": "Customer calls on WhatsApp", "config": {}}}]
    for i, node in enumerate(graph["nodes"]):
        cfg = dict(node.get("config", {}))
        if node["type"] == "menu":
            cfg["keys"] = "".join(edge.get("condition","")[6:] for edge in graph["edges"]
                if edge["from"] == node["id"] and edge.get("condition","").startswith("digit:"))
        nodes.append({"id": node["id"], "type": "custom", "position": node.get("position") or {"x": 0, "y": i*180},
            "data": {"nodeType": REVERSE[node["type"]], "config": cfg}})
    edges = [{"id": "voice-entry", "source": trigger, "target": graph["entry_node"], "sourceHandle": "default"}]
    for i, edge in enumerate(graph["edges"]):
        edges.append({"id": "voice-edge-" + str(i), "source": edge["from"], "target": edge["to"], "sourceHandle": edge.get("condition","default")})
    return {"nodes": nodes, "edges": edges}


def published_graph(name, account=None):
    import frappe
    row = frappe.db.get_value(FLOW, name, ["graph_json", "published_version", "is_active", "trigger_type"], as_dict=True)
    if not row or not row.is_active or row.trigger_type != TRIGGER_TYPE or not row.published_version:
        raise GraphError("Active published voice flow unavailable.")
    version = int(row.published_version)
    revision = frappe.db.get_value("Automation Flow Version", {"flow": name, "version": version},
        ["graph_json", "trigger_type"], as_dict=True)
    if not revision or revision.trigger_type != TRIGGER_TYPE or revision.graph_json != row.graph_json:
        raise GraphError("Native voice publication does not match its archived version.")
    graph = validate_native(revision.graph_json, account, runtime=True)
    graph["published_version"] = version
    return graph


def require_chat_graph(graph):
    if has_voice(graph):
        raise GraphError("Voice steps require the voice runtime; mixed-channel execution is not enabled.")

def require_deletable(name):
    """Keep mapped voice definitions and publication history available."""
    import frappe
    if frappe.db.exists("OneChat Account", {"voice_flow":name}) or frappe.db.exists(
        "Automation Flow Version", {"flow": name, "trigger_type": TRIGGER_TYPE}):
        frappe.throw("Deactivate or unmap this voice flow instead of deleting its publication history.")
    if frappe.db.table_exists("OneChat Call Invitation") and frappe.db.exists(
        "OneChat Call Invitation", {"origin_flow": name}):
        frappe.throw("This flow has call invitation history. Deactivate it instead of deleting it.")
