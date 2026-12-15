"""Notify only agents authorized for the particular account and contact."""
import frappe


def incoming(doc):
	from onechat.calling.agent import visible
	from onechat.calling.offers import may_answer
	from onechat.inbox.visibility import app_users
	from onechat.workspace.session import can_use_app

	try:
		from onechat.workspace.push_outbox import enqueue
		enqueue("call", doc.name)
	except Exception:
		pass

	try:
		from onechat.calling.mobile_runtime import offered
		offered(doc)
	except Exception:
		pass

	try:
		from onechat.calling.native_push_outbox import schedule

		schedule(doc)
	except Exception:
		pass

	# Realtime is advisory; the call API repeats all permission checks.
	# No caller name, number, SDP, or call identifier in the notification.
	try:
		for user in set(app_users()):
			if can_use_app(user) and visible(doc, user) and may_answer(doc, user):
				frappe.publish_realtime("onechat_voice_incoming", {}, user=user, after_commit=True)
	except Exception:
		# Notification failure must not undo an already negotiated media session.
		return
