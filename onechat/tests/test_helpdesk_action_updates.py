from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from onechat.inbox import conversation_actions as actions


class TestHelpdeskActionUpdates(TestCase):
	def test_update_calls_normal_document_save(self):
		ticket = MagicMock()
		ticket.name = "T1"
		ticket.status = "Resolved"
		ticket.priority = "High"
		ticket.get.return_value = "Resolved"
		meta = MagicMock()
		meta.get_field.return_value = SimpleNamespace(fieldtype="Select", options="Open\nResolved")
		with patch.object(actions, "scoped_ticket", return_value=ticket) as scoped, patch.object(actions.frappe, "get_meta", return_value=meta):
			result = actions.update_ticket_field("chat", {"ticket": "T1", "status": "Resolved"}, "status")
			scoped.assert_called_once_with("chat", "T1", write=True)
			ticket.set.assert_called_once_with("status", "Resolved")
			ticket.save.assert_called_once_with()
			ticket.reload.assert_called_once_with()
			self.assertEqual(result["status"], "Resolved")

	def test_disallowed_status_rejected_before_write(self):
		ticket = MagicMock()
		meta = MagicMock()
		meta.get_field.return_value = SimpleNamespace(fieldtype="Select", options="Open\nResolved")
		with patch.object(actions, "scoped_ticket", return_value=ticket), patch.object(actions.frappe, "get_meta", return_value=meta), patch.object(actions.frappe, "throw", side_effect=ValueError):
			with self.assertRaises(ValueError):
				actions.update_ticket_field("chat", {"ticket": "T1", "status": "Invented"}, "status")
			ticket.save.assert_not_called()

	def test_internal_note_is_escaped(self):
		ticket = MagicMock()
		ticket.name = "T1"
		ticket.status = "Open"
		with patch.object(actions, "scoped_ticket", return_value=ticket):
			actions.add_ticket_note("chat", {"ticket": "T1", "content": "<script>\nhello"})
			ticket.new_comment.assert_called_once_with("&lt;script&gt;<br>hello", attachments=[])

	def test_write_permission_required_for_updates(self):
		with patch.object(actions.integrations, "find", return_value={"name": "helpdesk"}), patch.object(actions, "can", side_effect=lambda doctype, permission: permission == "read"):
			self.assertFalse(actions.permitted("update_ticket_status", ""))
			self.assertFalse(actions.permitted("add_ticket_note", ""))
