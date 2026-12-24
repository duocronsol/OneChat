"""Focused regression tests for conversation-scoped web controls."""

from datetime import datetime
from unittest.mock import MagicMock, patch

import frappe

from onechat.automation import steps
from onechat.inbox import issue_ingress, issue_selector
from onechat.inbox import issue_store as store
from onechat.inbox import issue_workspace as workspace
from onechat.tests.compat import UnitTestCase


class TestWebIssueControls(UnitTestCase):
	def test_transfer_does_not_reread_revoked_conversation(self):
		row = frappe._dict(name="I", assigned_to="old", team="T")
		with (
			patch.object(workspace, "guard", return_value="old"),
			patch.object(workspace.session, "is_admin", return_value=False),
			patch.object(store, "read", return_value=row) as read,
			patch.object(store, "set_owner") as assign,
		):
			result = workspace.assign("I", "new")
		self.assertEqual(result, {"conversation": None, "transferred": True})
		read.assert_called_once_with("I", "old")
		assign.assert_called_once_with("I", "old", "new", "T")

	def test_review_queue_requires_admin(self):
		with (
			patch.object(workspace, "guard", return_value="agent"),
			patch.object(workspace.session, "require_admin", side_effect=frappe.PermissionError),
			patch.object(frappe, "get_all") as get_all,
		):
			with self.assertRaises(frappe.PermissionError):
				workspace.review_list()
		get_all.assert_not_called()

	def test_split_refuses_incomplete_quote_chain(self):
		row = frappe._dict(name="I", contact="C", whatsapp_account="A", assigned_to="agent")
		msg = frappe._dict(name="M", message_id="wamid.m", reply_to_message_id="wamid.parent")
		with (
			patch.object(frappe.db, "get_values", return_value=[msg]),
			patch.object(frappe.db, "exists", return_value=False),
			patch.object(frappe, "throw", side_effect=frappe.ValidationError),
			patch.object(store, "create") as create,
		):
			with self.assertRaises(frappe.ValidationError):
				store.split_locked(row, "Subject", ["M"])
		create.assert_not_called()

	def test_flow_target_cannot_cross_owner(self):
		row = frappe._dict(name="I", contact="C", whatsapp_account="A", assigned_to="agent", team="T")
		other = frappe._dict(name="I2", issue_access_state="Verified", assigned_to="other", team="T")
		with (
			patch.object(steps, "text_of", return_value="I2"),
			patch.object(frappe.db, "get_value", return_value=other),
			patch.object(store, "deny", side_effect=frappe.PermissionError),
		):
			with self.assertRaises(frappe.PermissionError):
				steps.issue_target(MagicMock(), row, {})

	def test_subject_action_requires_verified_context(self):
		run = MagicMock()
		run.effect.return_value = True
		with (
			patch.object(steps, "text_of", return_value="Billing"),
			patch.object(steps, "scoped_issue", return_value=None),
			patch.object(frappe, "throw", side_effect=frappe.ValidationError),
			patch.object(frappe.db, "set_value") as update,
		):
			with self.assertRaises(frappe.ValidationError):
				steps.issue_set_subject(run, "node", {})
		update.assert_not_called()

	def test_create_simulation_does_not_create_issue(self):
		run = MagicMock()
		run.effect.return_value = False
		with patch.object(steps, "text_of", return_value="Billing"), patch.object(store, "create") as create:
			steps.issue_create(run, "node", {})
		create.assert_not_called()

	def test_explicit_choose_command_offers_menu(self):
		row = frappe._dict(
			name="M",
			type="Incoming",
			content_type="text",
			message="Choose conversation",
			whatsapp_contact="C",
			whatsapp_account="A",
			issue_route_state=None,
			is_reply=0,
		)
		with (
			patch.object(store, "lock_contact"),
			patch.object(frappe.db, "get_value", return_value=row),
			patch.object(frappe.db, "set_value"),
			patch.object(issue_selector, "offer", return_value={"choices": []}) as offer,
			patch.object(store, "route_message") as route,
		):
			result = issue_ingress.route("M", "C", "A")
		self.assertEqual(result["action"], "menu")
		offer.assert_called_once_with("C", "A", "M")
		route.assert_not_called()

	def test_newer_pending_menu_suspends_selected_context(self):
		with (
			patch.object(
				frappe.db,
				"get_value",
				return_value=frappe._dict(target_issue="I", modified="2026-12-17 00:00:00"),
			),
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(issue_selector, "now_datetime", return_value=datetime(2026, 12, 17, 1, 0)),
		):
			self.assertIsNone(issue_selector.selected_issue("C", "A"))

	def test_linked_navigation_anchor_cannot_be_reused_as_normal_choice(self):
		row = frappe._dict(
			type="Incoming",
			whatsapp_contact="C",
			whatsapp_account="A",
			issue_route_state="Linked",
			issue_conversation="I",
		)
		with patch.object(frappe.db, "exists", return_value=True) as lookup:
			self.assertFalse(issue_selector.anchor_valid(row, "C", "A"))
			self.assertTrue(issue_selector.anchor_valid(row, "C", "A", True))
			self.assertFalse(issue_selector.anchor_valid(row, "C", "OTHER", True))
		lookup.assert_called_once_with(
			store.ISSUE,
			{
				"name": "I",
				"contact": "C",
				"whatsapp_account": "A",
				"issue_access_state": "Verified",
				"status": ["in", ["Open", "Pending"]],
			},
		)

	def test_managed_call_never_guesses_latest_issue(self):
		from onechat.calling import conversation_episode as episode
		from onechat.inbox import issue_security

		call = frappe._dict(name="CALL", contact="C", account="A", conversation=None, status="Connected")
		contact = frappe._dict(disable=0, channel="WhatsApp", whatsapp_account="A")
		with (
			patch.object(episode.ledger, "lock", return_value=call),
			patch.object(frappe.db, "get_value", return_value=contact),
			patch.object(issue_security, "managed", return_value=True),
			patch.object(frappe.db, "set_value") as write,
		):
			self.assertIsNone(episode.attach("CALL"))
		write.assert_not_called()

	def test_call_history_rechecks_exact_link_before_projecting(self):
		row = frappe._dict(name="I", contact="C", whatsapp_account="A", issue_access_state="Verified")
		invite = frappe._dict(name="INV", status="Claimed", voice_call="CALL", creation=None, expires_at=None)
		with (
			patch.object(workspace, "guard", return_value="agent"),
			patch.object(store, "read", return_value=row),
			patch.object(frappe, "get_all", return_value=[invite]),
			patch.object(frappe.db, "get_value", return_value=None) as lookup,
		):
			result = workspace.call_history("I")
		self.assertNotIn("call", result["rows"][0])
		self.assertEqual(
			lookup.call_args.args[1],
			{"name": "CALL", "contact": "C", "account": "A", "conversation": "I", "call_invitation": "INV"},
		)

	def test_auxiliary_session_json_is_not_agent_chat_history(self):
		from onechat.inbox import issue_security as security

		doc = frappe._dict(
			doctype="OneChat Flow Session", issue_conversation="I", contact="C", whatsapp_account="A"
		)
		row = frappe._dict(name="I", contact="C", whatsapp_account="A", assigned_to="agent")
		with (
			patch.object(security, "ready", return_value=True),
			patch.object(frappe.db, "get_value", return_value=row),
			patch.object(store, "allowed", return_value=True),
			patch.object(security.session, "is_admin", return_value=False),
		):
			self.assertFalse(security.aux_scope(doc, "agent", "read"))
		doc.whatsapp_account = "other"
		with (
			patch.object(security, "ready", return_value=True),
			patch.object(frappe.db, "get_value", return_value=row),
			patch.object(security.session, "is_admin", return_value=True),
		):
			self.assertFalse(security.aux_scope(doc, "admin", "read"))

	def test_historical_approval_refuses_changed_snapshot(self):
		row = frappe._dict(name="I", contact="C", whatsapp_account="A", issue_access_state="Review")
		with (
			patch.object(workspace, "guard", return_value="admin"),
			patch.object(workspace.session, "require_admin"),
			patch.object(workspace.session, "require_read"),
			patch.object(store, "read", return_value=row),
			patch.object(store, "lock_contact"),
			patch.object(store, "validate_owner"),
			patch.object(workspace, "_review_snapshot", return_value=(2, "new", [])),
			patch.object(frappe, "throw", side_effect=frappe.ValidationError),
			patch.object(frappe.db, "set_value") as write,
		):
			with self.assertRaises(frappe.ValidationError):
				workspace.review_approve("I", "agent", 2, "old", "APPROVE")
		write.assert_not_called()

	def test_older_delivery_receipt_cannot_clear_newer_issue_sla(self):
		from datetime import datetime

		from onechat.inbox import issue_runtime as runtime

		old = datetime(2026, 12, 17, 10)
		new = datetime(2026, 12, 17, 11)
		doc = frappe._dict(
			name="M",
			type="Outgoing",
			source="Agent",
			content_type="text",
			status="Success",
			creation=old,
			owner="agent",
			whatsapp_contact="C",
			whatsapp_account="A",
		)
		row = frappe._dict(
			name="I",
			contact="C",
			whatsapp_account="A",
			issue_access_state="Verified",
			first_response_at=old,
			opened_at=old,
			issue_sla_due_at=new,
		)
		with (
			patch.object(store, "lock_contact"),
			patch.object(frappe.db, "get_value", side_effect=[row, new]),
			patch.object(frappe.db, "set_value") as write,
		):
			runtime.response(doc, row)
		write.assert_not_called()

	def test_transferred_issue_never_alerts_former_owner(self):
		from datetime import datetime

		from onechat.inbox import issue_runtime as runtime

		stamp = datetime(2026, 12, 17, 10)
		issue = frappe._dict(name="I", contact="C", whatsapp_account="A", status="Open", assigned_to="new")
		reminder = frappe._dict(
			name="R",
			contact="C",
			issue_conversation="I",
			user="old",
			status="Pending",
			remind_at=stamp,
			creation=stamp,
			only_if_no_reply=0,
		)
		with (
			patch.object(store, "lock_contact"),
			patch.object(frappe.db, "get_value", side_effect=[issue, issue, reminder]),
			patch.object(store, "allowed", return_value=False),
			patch.object(runtime, "alert") as alert,
			patch.object(frappe.db, "set_value") as write,
		):
			runtime.run_reminder(reminder, stamp)
		alert.assert_not_called()
		write.assert_called_once_with(
			runtime.REMINDER, "R", {"status": "Skipped", "sent_at": None}, update_modified=False
		)

	def test_unanswered_snapshot_uses_exact_issue_and_owner(self):
		from onechat.inbox import issue_security, reply_reminders

		with (
			patch.object(issue_security, "ready", return_value=True),
			patch.object(store, "enabled_agent", return_value=True),
			patch.object(issue_security, "issue_predicate", return_value="i.issue_access_state='Verified'"),
			patch.object(frappe.db, "sql", return_value=[]) as sql,
		):
			self.assertEqual(reply_reminders.pending_issues("agent"), [])
		query, parameters = sql.call_args.args
		self.assertEqual(parameters, ("agent",))
		self.assertIn("m.issue_conversation=i.name", query)
		self.assertIn("answer.issue_conversation=i.name", query)
		self.assertIn("i.assigned_to=%s", query)
		self.assertIn("coalesce(i.issue_unread_count,0)>0", query)

	def test_due_flow_locks_contact_before_session(self):
		from datetime import datetime

		from onechat.automation import engine

		stamp = datetime(2026, 12, 17, 10)
		snapshot = frappe._dict(contact="C", whatsapp_account="A", issue_conversation="I")
		session = frappe._dict(
			name="S",
			contact="C",
			whatsapp_account="A",
			issue_conversation="I",
			status="Waiting",
			resume_at=stamp,
			waiting_for="Timer",
		)
		order = []
		with (
			patch.object(frappe, "get_all", return_value=["S"]),
			patch.object(frappe.db, "get_value", return_value=snapshot),
			patch.object(store, "lock_contact", side_effect=lambda *a: order.append("contact")),
			patch.object(frappe, "get_doc", side_effect=lambda *a, **kw: order.append("session") or session),
			patch.object(engine, "resume") as resume,
			patch.object(engine, "now_datetime", return_value=stamp),
			patch.object(frappe.db, "commit"),
		):
			engine.resume_due()
		self.assertEqual(order, ["contact", "session"])
		resume.assert_called_once_with(session, {"kind": "timer"})
