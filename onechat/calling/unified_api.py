"""Admin-only native canvas voice preview and non-destructive legacy import."""
import json

import frappe
from onechat.calling import unified
from onechat.calling.simulator import simulate_graph, clock_value, parse_outcomes
from onechat.calling.publish import parse_graph
from onechat.workspace.session import require_admin, require_app_user, require, require_read


def guard():
    require_app_user()
    require_admin()


@frappe.whitelist()
def legacy_flows():
    guard()
    return frappe.get_list("OneChat IVR Flow", fields=["name", "flow_name", "published_version"],
        order_by="modified desc", limit_page_length=200)


@frappe.whitelist(methods=["POST"])
def import_legacy(name: str, source: str = "published"):
    guard()
    require_read("OneChat IVR Flow", name)
    require("OneChat Flow", "create")
    row = frappe.get_doc("OneChat IVR Flow", name)
    if source not in ("published", "draft"):
        frappe.throw("Choose a published definition or draft.")
    definition = row.published_json if source == "published" else row.draft_json
    if not definition:
        frappe.throw("The selected legacy definition is unavailable.")
    # No data deletion, no account reassignment and no activation.
    return {"flow_name": row.flow_name + " (unified)", "graph": unified.import_graph(definition),
        "legacy_name": row.name}


@frappe.whitelist(methods=["POST"])
def simulate(graph_json: str, outcomes: str = "[]", at: str | None = None):
    guard()
    graph = unified.validate_native(graph_json)
    def resolve(ref):
        doctype, name = unified.split_ref(ref)
        require_read(doctype, name)
        if doctype == unified.FLOW:
            return unified.published_graph(name)
        row = frappe.get_doc(doctype, name)
        return parse_graph(row.published_json) if row.published_version else None
    return simulate_graph(graph, parse_outcomes(outcomes), clock_value(at), resolve,
        lambda team: bool(frappe.db.exists("OneChat Team", team)),
        user_exists=lambda _: True)
