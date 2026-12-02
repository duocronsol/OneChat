import frappe
from frappe.model.document import Document


class OneChatCallInvitation(Document):
    def validate(self):
        if not self.flags.onechat_invitation_write:
            frappe.throw("Call invitation records are managed by the voice coordinator.")

    def on_trash(self):
        frappe.throw("Call invitation records cannot be manually deleted.")
