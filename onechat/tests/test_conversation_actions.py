from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from onechat.inbox import conversation_actions as actions
from onechat.inbox.action_contract import ActionError


class TestConversationActions(TestCase):
	def test_role_gate(self):
		with patch.object(actions.frappe, "get_roles", return_value=["OneChat Agent"]), patch.object(actions, "can", return_value=True):
			self.assertFalse(actions.permitted("add_internal_note", "Accounts Manager"))
			self.assertTrue(actions.permitted("add_internal_note", "OneChat Agent"))
			self.assertFalse(actions.permitted("unknown", ""))

	def test_disabled_helpdesk(self):
		with patch.object(actions.integrations, "find", return_value=None):
			self.assertFalse(actions.permitted("view_ticket_status", ""))
			self.assertFalse(actions.permitted("create_helpdesk_ticket", ""))

	def test_ticket_status_requires_customer_and_record_permission(self):
		ticket = SimpleNamespace(name="42", customer="HD-A", subject="Test", status="Open", priority="High", check_permission=lambda _: None)
		with patch.object(actions.frappe, "get_doc", return_value=ticket), patch.object(actions.helpdesk, "customer_ids", return_value=["HD-A"]):
			self.assertEqual(actions.ticket_status("contact", {"ticket": "42"})["status"], "Open")
		with patch.object(actions.frappe, "get_doc", return_value=ticket), patch.object(actions.helpdesk, "customer_ids", return_value=["HD-B"]), patch.object(actions.frappe, "throw", side_effect=PermissionError):
			with self.assertRaises(PermissionError):
				actions.ticket_status("contact", {"ticket": "42"})

	def test_request_key_scopes_duplicate_requests(self):
		uid = "12345678-1234-1234-1234-123456789abc"
		first = actions.request_key("chat", "add_internal_note", "agent", uid)
		self.assertEqual(first, actions.request_key("chat", "add_internal_note", "agent", uid))
		self.assertNotEqual(first, actions.request_key("other", "add_internal_note", "agent", uid))
		self.assertNotEqual(first, actions.request_key("chat", "add_internal_note", "other", uid))
		with self.assertRaises(ActionError):
			actions.request_key("chat", "add_internal_note", "agent", "bad")
