"""Focused regression tests for conversation-scoped web controls."""
from unittest.mock import MagicMock, patch

import frappe

from onechat.automation import steps
from onechat.inbox import issue_store as store, issue_workspace as workspace, issue_ingress, issue_selector
from onechat.tests.compat import UnitTestCase


class TestWebIssueControls(UnitTestCase):
	def test_transfer_does_not_reread_revoked_conversation(self):
		row = frappe._dict(name="I", assigned_to="old", team="T")
		with (patch.object(workspace, "guard", return_value="old"),
			patch.object(workspace.session, "is_admin", return_value=False),
			patch.object(store, "read", return_value=row) as read,
			patch.object(store, "set_owner") as assign):
			result = workspace.assign("I", "new")
		self.assertEqual(result, {"conversation": None, "transferred": True})
		read.assert_called_once_with("I", "old")
		assign.assert_called_once_with("I", "old", "new", "T")

	def test_review_queue_requires_admin(self):
		with (patch.object(workspace, "guard", return_value="agent"),
			patch.object(workspace.session, "require_admin", side_effect=frappe.PermissionError),
			patch.object(frappe, "get_all") as get_all):
			with self.assertRaises(frappe.PermissionError):
				workspace.review_list()
		get_all.assert_not_called()

	def test_split_refuses_incomplete_quote_chain(self):
		row = frappe._dict(name="I", contact="C", whatsapp_account="A", assigned_to="agent")
		msg = frappe._dict(name="M", message_id="wamid.m", reply_to_message_id="wamid.parent")
		with (patch.object(frappe.db, "get_values", return_value=[msg]),
			patch.object(frappe.db, "exists", return_value=False),
			patch.object(frappe, "throw", side_effect=frappe.ValidationError),
			patch.object(store, "create") as create):
			with self.assertRaises(frappe.ValidationError):
				store.split_locked(row, "Subject", ["M"])
		create.assert_not_called()

	def test_flow_target_cannot_cross_owner(self):
		row = frappe._dict(name="I", contact="C", whatsapp_account="A", assigned_to="agent", team="T")
		other = frappe._dict(name="I2", issue_access_state="Verified", assigned_to="other", team="T")
		with (patch.object(steps, "text_of", return_value="I2"),
			patch.object(frappe.db, "get_value", return_value=other),
			patch.object(store, "deny", side_effect=frappe.PermissionError)):
			with self.assertRaises(frappe.PermissionError):
				steps.issue_target(MagicMock(), row, {})

	def test_subject_action_requires_verified_context(self):
		run = MagicMock()
		run.effect.return_value = True
		with (patch.object(steps, "text_of", return_value="Billing"),
			patch.object(steps, "scoped_issue", return_value=None),
			patch.object(frappe, "throw", side_effect=frappe.ValidationError),
			patch.object(frappe.db, "set_value") as update):
			with self.assertRaises(frappe.ValidationError):
				steps.issue_set_subject(run, "node", {})
		update.assert_not_called()

	def test_create_simulation_does_not_create_issue(self):
		run = MagicMock()
		run.effect.return_value = False
		with (patch.object(steps, "text_of", return_value="Billing"),
			patch.object(store, "create") as create):
			steps.issue_create(run, "node", {})
		create.assert_not_called()

	def test_explicit_choose_command_offers_menu(self):
		row = frappe._dict(name="M", type="Incoming", content_type="text", message="Choose conversation",
			whatsapp_contact="C", whatsapp_account="A", issue_route_state=None, is_reply=0)
		with (patch.object(store, "lock_contact"), patch.object(frappe.db, "get_value", return_value=row),
			patch.object(frappe.db, "set_value"), patch.object(issue_selector, "offer", return_value={"choices": []}) as offer,
			patch.object(store, "route_message") as route):
			result = issue_ingress.route("M", "C", "A")
		self.assertEqual(result["action"], "menu")
		offer.assert_called_once_with("C", "A", "M")
		route.assert_not_called()

	def test_newer_pending_menu_suspends_selected_context(self):
		with (patch.object(frappe.db, "get_value", return_value=frappe._dict(target_issue="I", modified="2026-12-17 00:00:00")),
			patch.object(frappe.db, "exists", return_value=True)):
			self.assertIsNone(issue_selector.selected_issue("C", "A"))

	def test_linked_navigation_anchor_cannot_be_reused_as_normal_choice(self):
		row = frappe._dict(type="Incoming", whatsapp_contact="C", whatsapp_account="A",
			issue_route_state="Linked", issue_conversation="I")
		with patch.object(frappe.db, "exists", return_value=True) as lookup:
			self.assertFalse(issue_selector.anchor_valid(row, "C", "A"))
			self.assertTrue(issue_selector.anchor_valid(row, "C", "A", True))
			self.assertFalse(issue_selector.anchor_valid(row, "C", "OTHER", True))
		lookup.assert_called_once_with(store.ISSUE, {"name": "I", "contact": "C",
			"whatsapp_account": "A", "issue_access_state": "Verified"})

	def test_managed_call_never_guesses_latest_issue(self):
		from onechat.calling import conversation_episode as episode
		from onechat.inbox import issue_security

		call = frappe._dict(name="CALL", contact="C", account="A", conversation=None, status="Connected")
		contact = frappe._dict(disable=0, channel="WhatsApp", whatsapp_account="A")
		with (patch.object(episode.ledger, "lock", return_value=call),
			patch.object(frappe.db, "get_value", return_value=contact),
			patch.object(issue_security, "managed", return_value=True),
			patch.object(frappe.db, "set_value") as write):
			self.assertIsNone(episode.attach("CALL"))
		write.assert_not_called()

	def test_call_history_rechecks_exact_link_before_projecting(self):
		row = frappe._dict(name="I", contact="C", whatsapp_account="A", issue_access_state="Verified")
		invite = frappe._dict(name="INV", status="Claimed", voice_call="CALL", creation=None, expires_at=None)
		with (patch.object(workspace, "guard", return_value="agent"),
			patch.object(store, "read", return_value=row),
			patch.object(frappe, "get_all", return_value=[invite]),
			patch.object(frappe.db, "get_value", return_value=None) as lookup):
			result = workspace.call_history("I")
		self.assertNotIn("call", result["rows"][0])
		self.assertEqual(lookup.call_args.args[1], {"name": "CALL", "contact": "C", "account": "A",
			"conversation": "I", "call_invitation": "INV"})

	def test_auxiliary_session_json_is_not_agent_chat_history(self):
		from onechat.inbox import issue_security as security
		doc = frappe._dict(doctype="OneChat Flow Session", issue_conversation="I", contact="C", whatsapp_account="A")
		row = frappe._dict(name="I", contact="C", whatsapp_account="A", assigned_to="agent")
		with (patch.object(security, "ready", return_value=True),
			patch.object(frappe.db, "get_value", return_value=row),
			patch.object(store, "allowed", return_value=True),
			patch.object(security.session, "is_admin", return_value=False)):
			self.assertFalse(security.aux_scope(doc, "agent", "read"))
		doc.whatsapp_account = "other"
		with (patch.object(security, "ready", return_value=True),
			patch.object(frappe.db, "get_value", return_value=row),
			patch.object(security.session, "is_admin", return_value=True)):
			self.assertFalse(security.aux_scope(doc, "admin", "read"))

	def test_historical_approval_refuses_changed_snapshot(self):
		row = frappe._dict(name="I", contact="C", whatsapp_account="A", issue_access_state="Review")
		with (patch.object(workspace, "guard", return_value="admin"),
			patch.object(workspace.session, "require_admin"),
			patch.object(workspace.session, "require_read"),
			patch.object(store, "read", return_value=row),
			patch.object(store, "lock_contact"), patch.object(store, "validate_owner"),
			patch.object(workspace, "_review_snapshot", return_value=(2, "new", [])),
			patch.object(frappe, "throw", side_effect=frappe.ValidationError),
			patch.object(frappe.db, "set_value") as write):
			with self.assertRaises(frappe.ValidationError):
				workspace.review_approve("I", "agent", 2, "old", "APPROVE")
		write.assert_not_called()
