"""Admin-only IVR configuration endpoints; does not activate inbound calling."""
import frappe
from frappe import _

from onechat.calling.graph import GraphError
from onechat.calling.publish import parse_draft, parse_graph, validate_publish
from onechat.workspace.session import require_admin, require_app_user

FLOW = "OneChat IVR Flow"


def guard():
	require_app_user()
	require_admin()


def load(name, permission="read"):
	doc = frappe.get_doc(FLOW, name)
	doc.check_permission(permission)
	return doc


def snapshot(doc):
	return {"name": doc.name, "flow_name": doc.flow_name, "draft_json": doc.draft_json,
		"published_version": doc.published_version or 0, "modified": str(doc.modified)}


@frappe.whitelist()
def list_flows():
	guard()
	return frappe.get_list(FLOW, fields=["name", "flow_name", "published_version", "modified"],
		order_by="modified desc", limit_page_length=200)


@frappe.whitelist()
def get_flow(name: str):
	guard()
	return snapshot(load(name))


@frappe.whitelist(methods=["POST"])
def save_draft(flow_name: str, draft_json: str, name: str | None = None, modified: str | None = None):
	guard()
	try:
		parse_draft(draft_json)
	except GraphError as exc:
		frappe.throw(str(exc))
	flow_name = flow_name.strip()
	if not flow_name or len(flow_name) > 140:
		frappe.throw(_("Enter a valid flow name."))
	if name:
		doc = load(name, "write")
		if not modified or str(doc.modified) != modified:
			frappe.throw(_("This flow changed. Reload before saving."))
	else:
		doc = frappe.new_doc(FLOW)
	doc.flow_name = flow_name
	doc.draft_json = draft_json
	doc.save()
	return snapshot(doc)


@frappe.whitelist(methods=["POST"])
def check_graph(draft_json: str, name: str | None = None):
	guard()
	try:
		validate_publish(parse_graph(draft_json),
			lambda team: bool(frappe.db.exists("OneChat Team", team)),
			lambda flow: flow != name and bool(frappe.db.get_value(FLOW, flow, "published_version")))
	except GraphError as exc:
		frappe.throw(str(exc))
	return True


@frappe.whitelist(methods=["POST"])
def publish_flow(name: str, modified: str):
	guard()
	doc = load(name, "write")
	if str(doc.modified) != modified:
		frappe.throw(_("This flow changed. Reload before publishing."))
	doc.publish(modified=modified)
	return snapshot(load(name))


@frappe.whitelist()
def choices():
	guard()
	return {
		"teams": frappe.get_list("OneChat Team", pluck="name", limit_page_length=200),
		"flows": frappe.get_list(FLOW, filters={"published_version": [">", 0]},
			fields=["name", "flow_name"], limit_page_length=200),
	}


@frappe.whitelist()
def revisions(name: str):
	guard()
	load(name)
	from onechat.calling.revisions import REVISION
	return frappe.get_list(REVISION, filters={"flow": name},
		fields=["revision", "published_by", "published_at", "definition_hash"],
		order_by="revision desc", limit_page_length=100)


@frappe.whitelist(methods=["POST"])
def restore_draft(name: str, revision: int, modified: str):
	guard()
	from onechat.calling.revisions import REVISION, key, definition, lock_current
	lock_current(name, modified)
	doc = load(name, "write")
	if str(doc.modified) != modified:
		frappe.throw(_("This flow changed. Reload before restoring."))
	row = frappe.get_doc(REVISION, key(name, revision))
	row.check_permission("read")
	if row.flow != name:
		frappe.throw(_("Revision does not belong to this flow."))
	doc.draft_json = definition(row)
	doc.save()
	return snapshot(doc)


@frappe.whitelist(methods=["POST"])
def simulate(draft_json: str, outcomes: str = "[]", name: str | None = None, at: str | None = None):
	guard()
	from onechat.calling.simulator import simulate_graph, clock_value, parse_outcomes
	try:
		graph = parse_graph(draft_json)
		def resolve(target):
			if target == name:
				raise GraphError("A flow cannot jump to itself.")
			row = load(target)
			return parse_graph(row.published_json) if row.published_version else None
		return simulate_graph(graph, parse_outcomes(outcomes), clock_value(at),
			resolve, lambda team: bool(frappe.db.exists("OneChat Team", team)))
	except (GraphError, ValueError, TypeError) as exc:
		frappe.throw(str(exc))
