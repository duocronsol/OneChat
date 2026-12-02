import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime

from onechat.calling.graph import GraphError
from onechat.calling.publish import parse_draft, parse_graph, validate_publish
from onechat.workspace.session import require_admin, require_app_user, require


class OneChatIVRFlow(Document):
	def validate(self):
		try:
			parse_draft(self.draft_json)
		except GraphError as exc:
			frappe.throw(str(exc))
		before = self.get_doc_before_save()
		if not self.flags.onechat_publish:
			for key in ("published_json", "published_version", "published_by", "published_at"):
				self.set(key, before.get(key) if before else None)

	@frappe.whitelist(methods=["POST"])
	def publish(self, modified=None):
		require_app_user()
		require_admin()
		require(self.doctype, "write", self.name)
		if self.is_new():
			frappe.throw("Save the IVR draft first.")
		# Publish the saved document, not client-supplied publication fields.
		from onechat.calling.revisions import archive, lock_current
		lock_current(self.name, modified or self.modified)
		doc = frappe.get_doc(self.doctype, self.name)
		doc.check_permission("write")
		if str(doc.modified) != str(modified or self.modified):
			frappe.throw("This flow changed. Reload before publishing.")
		try:
			validate_publish(
				parse_graph(doc.draft_json),
				lambda name: bool(frappe.db.exists("OneChat Team", name)),
				lambda name: name != doc.name and bool(frappe.db.get_value(doc.doctype, name, "published_version")),
			)
		except GraphError as exc:
			frappe.throw(str(exc))
		archive(doc)
		doc.flags.onechat_publish = True
		doc.published_json = doc.draft_json
		doc.published_version = (doc.published_version or 0) + 1
		doc.published_by = frappe.session.user
		doc.published_at = now_datetime()
		doc.save()
		archive(doc)
		return doc.published_version
