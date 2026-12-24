import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


class OneChatSettings(Document):
	def validate(self):
		if self.has_value_changed("issue_inbox_enabled"):
			user = frappe.session.user
			if user != "Administrator" and "OneChat Admin" not in frappe.get_roles(user):
				frappe.throw(
					_("Only OneChat Admin can enable or disable the Issue Inbox."), frappe.PermissionError
				)

		from onechat.automation import run_as

		run_as.check_user(self.get("automation_user"))
		self.validate_retention()
		from onechat.inbox.issue_retention import validate_settings

		validate_settings(self)

	def on_update(self):
		if self.has_value_changed("agent_visibility"):
			from onechat.inbox.visibility import invalidate_access

			invalidate_access()

	def validate_retention(self):
		from onechat.workspace.retention import MIN_MEDIA_DAYS, MIN_MESSAGE_DAYS

		if not cint(self.get("retention_enabled")):
			return
		if cint(self.get("message_retention_days")) < MIN_MESSAGE_DAYS:
			frappe.throw(_("Keep messages for at least {0} days.").format(MIN_MESSAGE_DAYS))
		if cint(self.get("media_retention_days")) < MIN_MEDIA_DAYS:
			frappe.throw(_("Keep media files for at least {0} days.").format(MIN_MEDIA_DAYS))
		if cint(self.get("media_retention_days")) > cint(self.get("message_retention_days")):
			frappe.throw(_("Media can't be kept longer than the messages they belong to."))
