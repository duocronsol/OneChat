import frappe
from frappe.model.document import Document


class AutomationFlowVersion(Document):
	def validate(self):
		# Protect native voice publications without changing legacy chat-version
		# permissions or lifecycle. Only the normal snapshot helper can create one.
		old = self.get_doc_before_save()
		if self.trigger_type == "WhatsApp Call" or (old and old.trigger_type == "WhatsApp Call"):
			if not self.is_new() or not self.flags.onechat_native_archive:
				frappe.throw("Native voice publication versions are immutable.")

	def on_trash(self):
		if self.trigger_type == "WhatsApp Call":
			frappe.throw("Native voice publication versions cannot be deleted.")
