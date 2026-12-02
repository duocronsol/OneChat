import frappe
from frappe.model.document import Document
from onechat.calling.revisions import digest


class OneChatIVRRevision(Document):
	def validate(self):
		if not self.is_new() or not self.flags.onechat_archive:
			frappe.throw("IVR revisions are immutable.")
		if self.definition_hash != digest(self.definition):
			frappe.throw("Invalid IVR revision checksum.")

	def on_trash(self):
		frappe.throw("Published IVR revisions cannot be deleted.")
