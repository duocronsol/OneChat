"""Validate IVR v2 graphs before publication.

Graph vocabulary follows Whatomate's documented IVR graph format.
This is an original implementation; it does not execute calls.
"""

from collections import defaultdict

NODE_TYPES = frozenset(
	{"greeting", "menu", "gather", "http_callback", "transfer", "transfer_user", "dial_extension", "goto_flow", "timing", "hangup", "continue_chat", "issue_create", "issue_select", "issue_subject", "issue_assign", "issue_split", "issue_link", "issue_resolve", "issue_selection", "continue_flow"}
)
TERMINAL = frozenset({"goto_flow", "hangup", "continue_chat", "continue_flow"})
MAX_NODES = 200
MAX_EDGES = 1000
OUTPUTS = {
	"greeting": {"default"},
	**{kind: {"default", "error"} for kind in ("issue_create", "issue_select", "issue_subject", "issue_assign", "issue_split", "issue_link", "issue_resolve")},
	"issue_selection": {"existing", "new", "error"},
	"menu": {"default", "max_retries"},
	"gather": {"default", "max_retries"},
	"http_callback": {"default", "http:2xx", "http:non2xx"},
	"transfer": {"default", "completed", "no_answer", "abandoned"},
	"transfer_user": {"default", "no_answer"},
	"dial_extension": {"default", "no_answer", "max_retries"},
	"timing": {"default", "in_hours", "out_of_hours"},
}
DIGITS = frozenset("0123456789*#")


class GraphError(ValueError):
	pass


def fail(message):
	raise GraphError(message)


def identifier(value):
	return isinstance(value, str) and bool(value.strip()) and len(value) <= 140


def validate_graph(graph):
	"""Validate a bounded graph, returning it unchanged; raise GraphError otherwise.

	Cycles are allowed for retry menus; the media runtime must enforce a step and
	cross-flow budget. This is structural validation, not authorization of
	teams, audio files, or HTTP endpoints, which must be checked at publish.
	"""
	if not isinstance(graph, dict) or graph.get("version") != 2:
		fail("Expected an IVR graph with version 2.")
	nodes, edges = graph.get("nodes"), graph.get("edges")
	if not isinstance(nodes, list) or not 1 <= len(nodes) <= MAX_NODES:
		fail("An IVR graph needs between 1 and 200 nodes.")
	if not isinstance(edges, list) or len(edges) > MAX_EDGES:
		fail("Invalid or oversized edge list.")

	by_id = {}
	for node in nodes:
		if not isinstance(node, dict):
			fail("Every node must be an object.")
		key, kind = node.get("id"), node.get("type")
		if not identifier(key) or key in by_id:
			fail("Node identifiers must be unique nonempty strings.")
		if not isinstance(kind, str) or kind not in NODE_TYPES:
			fail(f"Unsupported IVR node type at {key}.")
		if not isinstance(node.get("config", {}), dict):
			fail(f"Invalid configuration at {key}.")
		by_id[key] = node

	entry = graph.get("entry_node")
	if not identifier(entry) or entry not in by_id:
		fail("Entry node must reference an existing node.")

	adjacency = defaultdict(list)
	handles = set()
	for edge in edges:
		if not isinstance(edge, dict):
			fail("Every edge must be an object.")
		source, target = edge.get("from"), edge.get("to")
		if not identifier(source) or not identifier(target) or source not in by_id or target not in by_id:
			fail("Every edge must connect existing nodes.")
		condition = edge.get("condition", "default")
		kind = by_id[source]["type"]
		if kind in TERMINAL:
			fail(f"Terminal node {source} cannot have outgoing edges.")
		if not isinstance(condition, str):
			fail(f"Invalid edge condition at {source}.")
		menu_digit = kind == "menu" and condition.startswith("digit:") and condition[6:] in DIGITS
		if condition not in OUTPUTS[kind] and not menu_digit:
			fail(f"Unsupported output {condition} for {kind}.")
		if (source, condition) in handles:
			fail(f"Duplicate output {condition} at {source}.")
		handles.add((source, condition))
		adjacency[source].append(target)

	for key, node in by_id.items():
		kind = node["type"]
		if kind not in TERMINAL and kind not in ("transfer", "transfer_user") and not adjacency[key]:
			fail(f"Node {key} has no continuation.")

	reachable = set()
	pending = [entry]
	while pending:
		key = pending.pop()
		if key not in reachable:
			reachable.add(key)
			pending.extend(adjacency[key])
	if reachable != set(by_id):
		fail("All nodes must be reachable from the entry node.")
	if not any(
		node["type"] in TERMINAL or (node["type"] in ("transfer", "transfer_user") and not adjacency[key])
		for key, node in by_id.items()
	):
		fail("Flow must have a terminal exit.")
	return graph
