from unittest.mock import Mock, patch

import frappe
from frappe.utils import add_days, now_datetime

from onechat.calling.voice_issue import reference
from onechat.inbox import issue_delivery, issue_selector as selector, issue_survey
from onechat.tests.compat import UnitTestCase


class TestReference(UnitTestCase):
	def test_choices(self):
		for navigation in (False, True):
			for new in (True, False):
				row = frappe._dict(contact="C", account="A", state="Pending", navigation=navigation,
					action="New" if new else "Continue", target_issue=None if new else "I",
					expires_at=add_days(now_datetime(), 1), pending_message="M")
				with (
					patch.object(selector, "TOKEN"), patch.object(selector.store, "lock_contact"),
					patch.object(selector, "pending", return_value=frappe._dict(name="M", content_type="image")),
					patch.object(selector, "anchor_valid", return_value=True),
					patch.object(frappe.db, "get_value", side_effect=[row, "I"]),
					patch.object(frappe.db, "exists", return_value=True),
					patch.object(frappe.db, "set_value"), patch.object(frappe.db, "sql"),
					patch("onechat.inbox.issue_assignment.pick", return_value=(None, None)),
					patch.object(selector.store, "create", return_value=frappe._dict(name="I")),
					patch.object(selector.store, "route_message", return_value={
						"issue": "I", "action": "create" if new else "route"}),
					patch.object(frappe, "enqueue") as enqueue,
				):
					selector.consume("C", "A", "token")
					if new:
						enqueue.assert_called_once()
						self.assertTrue(enqueue.call_args.kwargs["enqueue_after_commit"])
						self.assertEqual(enqueue.call_args.kwargs["issue"], "I")
					else:
						enqueue.assert_not_called()

	def test_reference(self):
		row = frappe._dict(name="I", contact="C", whatsapp_account="A")
		with (
			patch.object(selector.store, "lock_contact"),
			patch.object(frappe.db, "exists", side_effect=[True, False, True, True, False]),
			patch.object(frappe.db, "get_value", return_value=row),
			patch.object(issue_survey, "transport", return_value=("123", None)),
			patch.object(frappe, "get_doc", return_value=Mock(status="Success")) as doc,
		):
			for i in range(3):
				issue_delivery.send_reference("I", "K", "C", "A")
			doc.assert_called_once()
			values = doc.call_args.args[0]
			self.assertIn(reference("I"), values["message"])
			self.assertEqual(values["issue_conversation"], "I")
			self.assertEqual(values["to"], "123")
			doc.return_value.insert.assert_called_once()
