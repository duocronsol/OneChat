"""Append-only published IVR snapshots; never store caller inputs here."""
import hashlib

import frappe
from onechat.calling.publish import parse_graph

REVISION = "OneChat IVR Revision"


def digest(definition):
	return hashlib.sha256(definition.encode("utf-8")).hexdigest()


def key(flow, revision):
	if type(revision) is not int or revision < 1:
		raise ValueError("Invalid revision.")
	return hashlib.sha256(f"{flow}\n{revision}".encode()).hexdigest()


def archive(doc):
	"""Caller holds the flow row lock. Writes roll back with publication."""
	if not doc.published_version:
		return
	definition = doc.published_json
	parse_graph(definition)
	name = key(doc.name, int(doc.published_version))
	checksum = digest(definition)
	if frappe.db.exists(REVISION, name):
		if frappe.db.get_value(REVISION, name, "definition_hash") != checksum:
			frappe.throw("Published revision checksum mismatch.")
		return
	row = frappe.get_doc({"doctype": REVISION, "revision_key": name,
		"flow": doc.name, "revision": doc.published_version, "definition": definition,
		"definition_hash": checksum, "published_by": doc.published_by,
		"published_at": doc.published_at})
	row.flags.onechat_archive = True
	row.insert(ignore_permissions=True)


def definition(row):
	if digest(row.definition) != row.definition_hash:
		raise ValueError("Published revision checksum mismatch.")
	parse_graph(row.definition)
	return row.definition


def lock_current(flow, modified):
	"""Compare against the current locking read, not an earlier MVCC snapshot."""
	rows = frappe.db.sql("select modified from `tabOneChat IVR Flow` where name=%s for update", (flow,))
	if not rows or str(rows[0][0]) != str(modified):
		frappe.throw("This flow changed. Reload before continuing.")
