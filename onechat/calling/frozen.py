"""Internal, bounded, transactional handoff of validated published IVR graphs.

The call row owns the snapshot until a worker claims it under a row lock.
No caller data, SDP, digits or provider secrets are added to the snapshot.
Do not expose this payload through call history or the agent API.
"""
import json
from onechat.calling.publish import MAX_BYTES, parse_graph
from onechat.calling.signaling import SignalError

MAX_FLOWS = 16
MAX_SNAPSHOT_BYTES = MAX_FLOWS * (MAX_BYTES + 1024)


def pack(root, flows):
    from onechat.calling.unified import native_ref, PREFIX
    if not isinstance(flows, dict) or not 1 <= len(flows) <= MAX_FLOWS or root not in flows:
        raise SignalError("Invalid frozen flow collection.")
    for ref, graph in flows.items():
        if not isinstance(ref, str) or not ref.startswith(PREFIX) or native_ref(ref[len(PREFIX):]) != ref:
            raise SignalError("Invalid frozen flow reference.")
        if not isinstance(graph, dict) or type(graph.get("published_version")) is not int or graph["published_version"] < 1:
            raise SignalError("Invalid frozen flow revision.")
        parse_graph(json.dumps(graph, ensure_ascii=False))
        if any(n["type"] == "goto_flow" and n["config"]["flow"] not in flows for n in graph["nodes"]):
            raise SignalError("Missing frozen linked flow.")
    value = json.dumps({"root":root, "flows":flows}, ensure_ascii=False, separators=(",",":"))
    if len(value.encode("utf-8")) > MAX_SNAPSHOT_BYTES:
        raise SignalError("Frozen flow collection exceeds limit.")
    return value


def unpack(value, expected_root, expected_revision):
    if not isinstance(value, str) or not value or len(value.encode("utf-8")) > MAX_SNAPSHOT_BYTES:
        raise SignalError("Frozen flow unavailable.")
    try:
        data = json.loads(value)
        if data["root"] != expected_root:
            raise SignalError("Frozen flow mismatch.")
        flows = data["flows"]
        pack(expected_root, flows)
        if flows[expected_root]["published_version"] != expected_revision:
            raise SignalError("Frozen revision mismatch.")
        return flows
    except (ValueError, KeyError, TypeError, RecursionError):
        raise SignalError("Invalid frozen flow.") from None


def clear(doc):
    doc.ivr_frozen_graph = None


def claim(doc):
    """Called only under the call row lock; return None for duplicate/terminal jobs.

    Consume the snapshot exactly once. A crashed worker is expired by the
    existing call reaper, never restarted mid-menu with repeat side effects.
    """
    if not doc or doc.status != "IVR" or doc.first_agent_at or doc.ivr_started_at:
        return None
    from frappe.utils import now_datetime
    doc.ivr_started_at = now_datetime()
    value = doc.ivr_frozen_graph
    clear(doc)
    doc.save(ignore_permissions=True)
    return value or ""
