import frappe
from frappe.model.document import Document


class OneChatTeam(Document):
	def on_update(self):
		before = self.get_doc_before_save()
		if not before or self._access_signature(before) != self._access_signature(self):
			self._invalidate_access()

	def on_trash(self):
		self._invalidate_access()

	@staticmethod
	def _access_signature(doc):
		return (
			frozenset(row.user for row in doc.get("members") or []),
			frozenset(row.whatsapp_account for row in doc.get("accounts") or []),
		)

	@staticmethod
	def _invalidate_access():
		# Native Desk changes and API changes share the same invalidation path.
		from onechat.inbox.visibility import invalidate_access
		frappe.local.onechat_account_teams = None
		invalidate_access()
