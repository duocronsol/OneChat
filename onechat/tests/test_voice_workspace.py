from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch
import base64
import hashlib
import hmac

from onechat.calling import turn, history, offers, invite
from onechat.calling.state import Candidate
from onechat.integrations import projects, ticket_links
from onechat.inbox import conversation_actions as actions


class TestVoiceWorkspace(TestCase):
	def test_turn_secret_not_disclosed_and_expires(self):
		secret = "s"*32
		out = turn.ice_servers(["stun:stun.example.org"], ["turn:relay.example.org:3478?transport=udp"], secret, "user@example.org", now=100)
		self.assertEqual(len(out), 2)
		row = out[1]
		self.assertTrue(row["username"].startswith("7600:"))
		self.assertNotIn("user@example.org", row["username"])
		self.assertEqual(row["credential"], base64.b64encode(hmac.new(secret.encode(), row["username"].encode(), hashlib.sha1).digest()).decode())
		self.assertNotIn(secret, str(out))

	def test_invalid_turn_config_fails_closed(self):
		self.assertEqual(turn.ice_servers([], ["https://example.org"], "s"*32, "user"), [])
		self.assertEqual(turn.ice_servers([], ["turn:relay.example.org"], "short", "user"), [])

	def test_rotation_and_preferred_agent(self):
		candidates = [Candidate("a", True, 0, 1, 10), Candidate("b", True, 0, 1, 0), Candidate("c", True, 1, 1, 0)]
		self.assertEqual(offers.pick(candidates, "a", 0), "a")
		self.assertEqual(offers.pick(candidates, "a", 15), "b")
		self.assertEqual(offers.pick(candidates, "a", 30), "a")
		self.assertIsNone(offers.pick([candidates[-1]], None, 0))

	def test_history_metrics_distinguish_ivrs_and_agent_calls(self):
		start = datetime(2026, 12, 2, 12)
		rows = [{"status": "Completed", "started_at": start, "first_agent_at": start + timedelta(seconds=30), "ended_at": start + timedelta(seconds=90)},
			{"status": "Completed", "started_at": start, "ended_at": start + timedelta(seconds=20)},
			{"status": "Missed", "started_at": start}]
		with patch.object(history, "get_datetime", side_effect=lambda x:x):
			result = history.summarize(rows)
		self.assertEqual(result["completed"], 2)
		self.assertEqual(result["agent_connected"], 1)
		self.assertEqual(result["missed"], 1)
		self.assertEqual(result["average_wait_seconds"], 30)
		self.assertEqual(result["average_after_handoff_seconds"], 60)

	def test_project_scope_rejects_other_customer(self):
		project = SimpleNamespace(customer="other", check_permission=lambda _: None)
		with patch.object(projects.frappe, "get_doc", return_value=project), patch.object(projects, "customers", return_value=["mine"]), patch.object(projects.frappe, "throw", side_effect=PermissionError):
			with self.assertRaises(PermissionError):
				projects.scoped_project("chat", "project")

	def test_task_create_uses_normal_permissions(self):
		task = MagicMock()
		with patch.object(projects, "scoped_project", return_value=SimpleNamespace(name="P1")), patch.object(projects.frappe, "get_doc", return_value=task) as get:
			projects.create_task("chat", {"project":"P1", "subject":"Task", "description":"<script>"})
			self.assertEqual(get.call_args.args[0]["project"], "P1")
			self.assertEqual(get.call_args.args[0]["description"], "&lt;script&gt;")
			task.insert.assert_called_once_with()

	def test_reply_requires_explicit_confirmation(self):
		with patch.object(actions.frappe, "throw", side_effect=ValueError), patch.object(actions, "scoped_ticket") as scoped:
			with self.assertRaises(ValueError):
				actions.reply_ticket("chat", {"confirm":"NO", "ticket":"T1", "content":"Hello"})
			scoped.assert_not_called()

	def test_reply_uses_ticket_requester_and_refuses_instant_send(self):
		ticket = MagicMock()
		ticket.raised_by = "requester@example.org"
		ticket.instantly_send_email.return_value = False
		with patch.object(actions, "scoped_ticket", return_value=ticket), patch.object(actions, "validate_email_address", return_value=ticket.raised_by):
			actions.reply_ticket("chat", {"confirm":"SEND", "ticket":"T1", "content":"<b>hi</b>"})
			ticket.reply_via_agent.assert_called_once_with("&lt;b&gt;hi&lt;/b&gt;", to=ticket.raised_by, attachments=[])
			ticket.reply_via_agent.reset_mock()
			ticket.instantly_send_email.return_value = True
			with patch.object(actions.frappe, "throw", side_effect=ValueError), self.assertRaises(ValueError):
				actions.reply_ticket("chat", {"confirm":"SEND", "ticket":"T1", "content":"Hi"})
			ticket.reply_via_agent.assert_not_called()

	def test_ticket_link_requires_scoped_ticket(self):
		with patch("onechat.workspace.session.require"), patch.object(actions, "scoped_ticket", side_effect=PermissionError), patch.object(ticket_links.frappe, "get_doc") as get:
			with self.assertRaises(PermissionError):
				ticket_links.pin("chat", "T1")
			get.assert_not_called()


	def test_call_invitation_payload_has_native_voice_button(self):
		payload = invite.payload("Call our support team", {"button":"Call now","ttl_minutes":15})
		self.assertEqual(payload, {"type":"voice_call","body":{"text":"Call our support team"},"action":{"name":"voice_call","parameters":{"display_text":"Call now","ttl_minutes":15}}})
		for spec in ({"ttl_minutes":0},{"ttl_minutes":1441},{"ttl_minutes":True},{"button":"x"*21}):
			with self.assertRaises(ValueError):
				invite.payload("Hi", spec)

	def test_invitation_requires_explicit_account_opt_in(self):
		with patch("onechat.calling.settings.feature",side_effect=lambda account,field: account=="a" and field=="voice_cta"), patch("onechat.calling.ledger.account_enabled", return_value=True):
			self.assertTrue(invite.enabled_for("a"))
			self.assertFalse(invite.enabled_for("b"))
		with patch("onechat.calling.settings.feature",side_effect=lambda account,field: account=="a" and field=="voice_cta"), patch("onechat.calling.ledger.account_enabled", return_value=False):
			self.assertFalse(invite.enabled_for("a"))

	def test_invitation_does_not_send_without_confirmation(self):
		with patch.object(invite.frappe, "throw", side_effect=ValueError), patch.object(invite.frappe, "get_doc") as get:
			with self.assertRaises(ValueError):
				invite.send("chat", {"confirm":"NO", "message":"Call our team"})
			get.assert_not_called()

	def test_invitation_does_not_send_on_different_account(self):
		row = SimpleNamespace(whatsapp_account="other")
		with patch.object(invite.frappe, "get_doc", return_value=row) as get, patch.object(invite, "enabled_for", return_value=False), patch.object(invite.frappe, "throw", side_effect=PermissionError):
			with self.assertRaises(PermissionError):
				invite.send("chat", {"confirm":"SEND", "message":"Call our team"})
			get.assert_called_once_with("OneChat Contact", "chat")

	def test_legacy_invitation_uses_tracked_direct_service(self):
		from onechat.calling import direct_invitation
		with patch.object(invite.frappe,"get_doc",return_value=SimpleNamespace(whatsapp_account="a")),patch.object(invite,"enabled_for",return_value=True),patch.object(direct_invitation,"send",return_value={"status":"sent","reference":"inv"}) as send,patch.object(invite.conversations,"stop_for_agent") as stop:
			self.assertEqual(invite.send("chat",{"confirm":"SEND","message":"Call me"})["reference"],"inv")
			send.assert_called_once_with("chat","Call me",ttl_minutes=15,agent=invite.frappe.session.user,confirm="SEND")
			stop.assert_called_once_with("chat")
