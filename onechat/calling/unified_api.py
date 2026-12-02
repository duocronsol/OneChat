"""Admin-only native voice rehearsal and non-destructive import."""
import json
import frappe
from onechat.calling.unified import compile_voice, import_legacy, TRIGGER_TYPE
from onechat.calling.graph import GraphError
from onechat.calling.publish import parse_graph
from onechat.calling.simulator import simulate_graph, parse_outcomes, clock_value
from onechat.workspace.session import require_admin, require_app_user, require


def guard():
	require_app_user()
	require_admin()


def team_exists(team):
	return bool(frappe.db.exists("OneChat Team", team))


@frappe.whitelist(methods=["POST"])
def simulate(graph_json: str, outcomes: str = "[]", at: str | None = None):
	guard()
	try:
		graph = compile_voice(graph_json, team_exists)
		return simulate_graph(graph, parse_outcomes(outcomes), clock_value(at), lambda _: None, team_exists)
	except (GraphError, ValueError, TypeError) as exc:
		frappe.throw(str(exc))


@frappe.whitelist()
def legacy_choices():
	guard()
	return frappe.get_list("OneChat IVR Flow", fields=["name", "flow_name", "published_version"], order_by="modified desc", limit_page_length=100)


@frappe.whitelist(methods=["POST"])
def import_draft(name: str, source: str = "published"):
	guard()
	require("OneChat Flow", "create")
	doc = frappe.get_doc("OneChat IVR Flow", name)
	doc.check_permission("read")
	try:
		if source not in ("published", "draft"):
			raise GraphError("Select a published or draft definition.")
		raw = (doc.published_json or doc.draft_json) if source == "published" else doc.draft_json
		graph = import_legacy(parse_graph(raw))
		compile_voice(graph, team_exists)
	except (GraphError, ValueError, TypeError) as exc:
		frappe.throw(str(exc))
	# Return a draft to the canvas. The user chooses the name and saves.
	return {"flow_name": doc.flow_name + " (unified)", "trigger_type": TRIGGER_TYPE, "graph": graph}
