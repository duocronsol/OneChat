"""Agent-visible bounded call history and aggregate summaries."""
from datetime import datetime

import frappe
from frappe.utils import cint, get_datetime, add_to_date, now_datetime
from onechat.calling.agent import guard
from onechat.calling.route_access import history_access
from onechat.calling.ledger import CALL, FINAL
from onechat.inbox import visibility

FIELDS = ["name", "contact", "account", "status", "agent", "queue_team",
	"started_at", "accepted_at", "first_agent_at", "ended_at", "handoff_count", "transfer_count", "last_handoff_at"]
PAGE = 50


def seconds(start, end):
	if not start or not end:
		return None
	return max(0, int((get_datetime(end) - get_datetime(start)).total_seconds()))


def summarize(rows):
	talk, waits, completed, missed, connected = [], [], 0, 0, 0
	transferred, handoffs = 0, 0
	for row in rows:
		transferred += int(cint(row.get("transfer_count")) > 0)
		handoffs += cint(row.get("handoff_count"))
		if row.get("status") == "Completed":
			completed += 1
		if row.get("status") == "Missed":
			missed += 1
		if row.get("first_agent_at"):
			connected += 1
			waits.append(None if row.get("direction")=="Outbound" else seconds(row.get("started_at"), row.get("first_agent_at")))
			talk.append(seconds(row.get("first_agent_at"), row.get("ended_at")))
	def average(values):
		values = [v for v in values if v is not None]
		return round(sum(values) / len(values)) if values else None
	return {"total": len(rows), "completed": completed, "missed": missed,
		"agent_connected": connected, "transferred_calls": transferred, "handoffs": handoffs, "average_wait_seconds": average(waits),
		"average_after_handoff_seconds": average(talk)}


def serialize(row):
	return {**{k: row.get(k) for k in FIELDS},
		"duration_seconds": seconds(row.get("accepted_at"), row.get("ended_at")),
		"wait_seconds": seconds(row.get("started_at"), row.get("first_agent_at"))}


@frappe.whitelist()
def history(contact=None, days=7, start=0, status=None):
	guard()
	if contact:
		visibility.check(contact)
	days = min(90, max(1, cint(days)))
	start = min(5000, max(0, cint(start)))
	filters = {"creation": [">=", add_to_date(now_datetime(), days=-days)]}
	if contact:
		filters["contact"] = contact
	if status:
		if status not in FINAL:
			frappe.throw("Invalid call history status.")
		filters["status"] = status
	else:
		filters["status"] = ["in", sorted(FINAL)]
	# Page the source rows and then enforce per-conversation permissions. Do not
	# return raw counts of invisible records or pretend these are global metrics.
	raw = frappe.get_all(CALL, filters=filters, fields=FIELDS, order_by="creation desc, name desc",
		limit_start=start, limit_page_length=PAGE + 1)
	rows = [serialize(row) for row in raw[:PAGE] if history_access(row,frappe.session.user)]
	return {"rows": rows, "summary": summarize(rows), "next_start": start + PAGE,
		"has_more": len(raw) > PAGE and start + PAGE <= 5000}


@frappe.whitelist()
def journey(name: str):
	"""Only expose the node-type trace, never caller input, prompt or SDP."""
	import json
	from onechat.calling.graph import NODE_TYPES
	guard()
	doc = frappe.get_doc(CALL, name)
	if not history_access(doc,frappe.session.user):
		frappe.throw("Call history is not available.",frappe.PermissionError)
	try:
		trace = json.loads(doc.ivr_trace or "[]")
	except (TypeError, ValueError):
		trace = []
	if not isinstance(trace, list):
		trace = []
	from onechat.calling.invitation_tracking import history_context
	return {"steps": [kind for kind in trace[:100] if isinstance(kind, str) and kind in NODE_TYPES],
		"invited_from": history_context(doc),
		"chat_handoff": getattr(doc, "chat_handoff_status", None),
		"invitation_routed": bool(getattr(doc, "invitation_routed", 0)),
		"invitation_outcome": getattr(doc, "invitation_outcome", None),
		"status": doc.status, "flow": getattr(doc, "unified_flow", None) or doc.ivr_flow, "revision": doc.ivr_revision or None}
