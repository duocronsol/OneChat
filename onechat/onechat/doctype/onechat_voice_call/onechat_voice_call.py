from frappe.model.document import Document


class OneChatVoiceCall(Document):
	def on_update(self):
		from onechat.calling.activity_events import on_update
		on_update(self)
