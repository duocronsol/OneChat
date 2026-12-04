import frappe
from frappe.model.document import Document


class OneChatTeam(Document):
	def on_update(self):
		before = self.get_doc_before_save()
		if not before or self._access_signature(before) != self._access_signature(self):
			if before:
				from onechat.collaboration.channel_policy import revoke_removed
				revoke_removed(self.name, self._access_signature(before)[0] - self._access_signature(self)[0])
			self._invalidate_access()

	def on_trash(self):
		from onechat.collaboration import channel_policy, threads
		if channel_policy.ready() and frappe.db.exists(threads.THREAD, {"channel_team": self.name, "channel_visibility": channel_policy.RESTRICTED}):
			frappe.throw(frappe._("This team has restricted channels. Resolve channel ownership and retention before deleting the team."))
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
