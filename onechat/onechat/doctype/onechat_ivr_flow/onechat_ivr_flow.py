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
		frappe.throw("Legacy IVR is archived. Import and publish a native flow.")
