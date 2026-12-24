from datetime import datetime
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from onechat.calling import conversation_episode as e

AT = datetime(2026, 12, 3, 10)


def call(**kw):
	return SimpleNamespace(
		**dict(dict(conversation=None, contact="C1", account="a", started_at=AT, creation=AT), **kw)
	)


def contact(**kw):
	return SimpleNamespace(
		**dict(
			dict(
				name="C1",
				channel="WhatsApp",
				whatsapp_account="a",
				disable=0,
				assigned_to="agent",
				team="team",
				conversation_status="Open",
				resolved_at=None,
			),
			**kw,
		)
	)


class TestCallConversationEpisode(TestCase):
	def setUp(self):
		# These legacy episodes represent contacts outside the managed issue inbox.
		mock = patch("onechat.inbox.issue_security.managed", return_value=False)
		mock.start()
		self.addCleanup(mock.stop)

	def test_schedule_only_verified_matched_unlinked_calls(self):
		with (
			patch.object(e.frappe, "enqueue") as enqueue,
			patch.object(e.frappe.db, "after_commit") as commit,
		):
			for doc in (call(contact=None), call(contact=""), call(conversation="old")):
				e.schedule(doc, "call")
			enqueue.assert_not_called()
			e.schedule(call(), "call")
			enqueue.assert_not_called()
			callback = commit.add.call_args.args[0]
			callback()
			self.assertEqual(enqueue.call_args.kwargs["name"], "call")
			self.assertTrue(enqueue.call_args.kwargs["deduplicate"])

	def test_reuse_existing_episode_without_touching_messages(self):
		with (
			patch.object(e.ledger, "lock", return_value=call()),
			patch.object(e.frappe.db, "get_value", side_effect=[contact(), "episode"]) as read,
			patch.object(e.frappe.db, "set_value") as write,
			patch.object(e.frappe, "get_doc") as create,
			patch.object(e, "get_datetime", side_effect=lambda v: v),
		):
			self.assertEqual(e.attach("call"), "episode")
			self.assertTrue(all(c.kwargs["for_update"] for c in read.call_args_list))
			write.assert_called_once_with(
				e.ledger.CALL, "call", "conversation", "episode", update_modified=False
			)
			create.assert_not_called()

	def test_create_native_episode_preserves_ownership_and_counters(self):
		episode = MagicMock()
		episode.name = "episode"
		with (
			patch.object(e.ledger, "lock", return_value=call()),
			patch.object(e.frappe.db, "get_value", side_effect=[contact(), None]),
			patch.object(e.frappe.db, "set_value") as write,
			patch.object(e.frappe, "get_doc", return_value=episode) as create,
			patch.object(e, "get_datetime", side_effect=lambda v: v),
		):
			self.assertEqual(e.attach("call"), "episode")
			data = create.call_args.args[0]
			self.assertEqual(data["doctype"], e.CONVERSATION)
			self.assertEqual(data["assigned_to"], "agent")
			self.assertEqual(data["team"], "team")
			self.assertNotIn("incoming_count", data)
			self.assertNotIn("first_response_at", data)
			episode.insert.assert_called_once_with(ignore_permissions=True)
			write.assert_called_once_with(
				e.ledger.CALL, "call", "conversation", "episode", update_modified=False
			)

	def test_reject_cross_account_disabled_or_missing_contact(self):
		for c in (contact(whatsapp_account="other"), contact(disable=1), contact(channel="Instagram"), None):
			with (
				patch.object(e.ledger, "lock", return_value=call()),
				patch.object(e.frappe.db, "get_value", return_value=c),
				patch.object(e.frappe.db, "set_value") as write,
				patch.object(e.frappe, "get_doc") as create,
			):
				self.assertIsNone(e.attach("call"))
				write.assert_not_called()
				create.assert_not_called()

	def test_duplicate_job_does_not_create_another_episode(self):
		with (
			patch.object(e.ledger, "lock", return_value=call(conversation="episode")),
			patch.object(e.frappe.db, "get_value") as read,
		):
			self.assertIsNone(e.attach("call"))
			read.assert_not_called()

	def test_late_projection_respects_agent_resolution(self):
		later = datetime(2026, 12, 3, 11)
		with (
			patch.object(e.ledger, "lock", return_value=call()),
			patch.object(
				e.frappe.db,
				"get_value",
				side_effect=[contact(conversation_status="Resolved", resolved_at=later), "resolved-episode"],
			),
			patch.object(e.frappe.db, "set_value") as write,
			patch.object(e.frappe, "get_doc") as create,
			patch.object(e, "get_datetime", side_effect=lambda v: v),
		):
			self.assertEqual(e.attach("call"), "resolved-episode")
			write.assert_called_once_with(
				e.ledger.CALL, "call", "conversation", "resolved-episode", update_modified=False
			)
			create.assert_not_called()

	def test_new_call_reopens_older_resolved_contact_without_owner_change(self):
		earlier = datetime(2026, 12, 3, 9)
		episode = MagicMock()
		episode.name = "episode"
		with (
			patch.object(e.ledger, "lock", return_value=call()),
			patch.object(
				e.frappe.db,
				"get_value",
				side_effect=[contact(conversation_status="Resolved", resolved_at=earlier), None],
			),
			patch.object(e.frappe.db, "set_value") as write,
			patch.object(e.frappe, "get_doc", return_value=episode),
			patch.object(e, "get_datetime", side_effect=lambda v: v),
		):
			self.assertEqual(e.attach("call"), "episode")
			self.assertEqual(
				write.call_args_list[0].args[2],
				{"conversation_status": "Open", "resolved_at": None, "resolved_by": None},
			)
			self.assertEqual(write.call_args_list[1].args[2:4], ("conversation", "episode"))

	def test_projection_queue_failure_cannot_abort_call_receipt(self):
		with (
			patch.object(e.frappe, "enqueue", side_effect=RuntimeError("private")),
			patch.object(e.frappe.db, "after_commit") as commit,
		):
			e.schedule(call(), "call")
			commit.add.call_args.args[0]()

	def test_unprepared_call_does_not_compete_with_media_preparation(self):
		with (
			patch.object(e.ledger, "lock", return_value=call(status="Ringing", prepared=0)),
			patch.object(e.frappe.db, "get_value") as read,
			patch.object(e.frappe.db, "set_value") as write,
		):
			self.assertIsNone(e.attach("call"))
			read.assert_not_called()
			write.assert_not_called()
