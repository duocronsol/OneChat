"""Reservation and queue regressions. Mocked Frappe; no real Meta calls."""

from contextlib import ExitStack
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from onechat.calling import agent, history, ivr, ledger, offers
from onechat.calling import reservations as r
from onechat.calling.signaling import CallEvent

NOW = datetime(2026, 12, 2, 12, 0, 0)
USER = "agent@example.test"
TOKEN = "x" * 43


class Row(dict):
	__getattr__ = dict.get
	__setattr__ = dict.__setitem__


def row(**values):
	doc = Row(
		name="call",
		account="account",
		contact="contact",
		status="Queued",
		prepared=1,
		agent=None,
		queue_source="IVR",
		queue_team="Support",
		queue_since=NOW - timedelta(seconds=5),
		started_at=NOW - timedelta(seconds=10),
		answer_deadline=NOW + timedelta(seconds=100),
		reservation_owner=None,
		reservation_until=None,
		reservation_digest=None,
		provider_accepted=1,
		accepted_at=NOW,
		first_agent_at=None,
		handoff_count=0,
		transfer_count=0,
		save=MagicMock(),
		creation=NOW - timedelta(seconds=10),
	)
	doc.update(values)
	return doc


def leased(**values):
	doc = row(
		reservation_owner=USER,
		reservation_until=NOW + timedelta(seconds=20),
		reservation_digest=r.digest(TOKEN),
	)
	doc.update(values)
	return doc


class TestReservations(TestCase):
	def setUp(self):
		self.stack = ExitStack()
		self.addCleanup(self.stack.close)
		for module in (r, agent, offers, ledger, ivr):
			self.stack.enter_context(patch.object(module, "now_datetime", return_value=NOW))
		for module in (r, agent, offers, ledger, history):
			self.stack.enter_context(patch.object(module, "get_datetime", side_effect=lambda x: x))
		for module in (r, agent, ledger):
			self.stack.enter_context(
				patch.object(module, "add_to_date", side_effect=lambda x, **kw: x + timedelta(**kw))
			)
		self.stack.enter_context(patch.object(r.frappe, "session", SimpleNamespace(user=USER)))
		self.stack.enter_context(patch.object(r.frappe, "throw", side_effect=PermissionError))
		self.stack.enter_context(patch.object(agent, "guard"))
		self.stack.enter_context(patch.object(agent, "require_visible"))
		# Legacy fixture represents a parent with no private mobile race.
		self.stack.enter_context(patch("onechat.calling.mobile_admission.owns_parent", return_value=False))
		# No active internal leg in the queue fixtures.
		self.stack.enter_context(patch("onechat.calling.internal_pair.advisory", return_value=False))
		self.stack.enter_context(patch("onechat.calling.mixed_switch.enabled", return_value=False))
		self.stack.enter_context(patch("onechat.calling.inbound_switch.enabled", return_value=False))
		self.stack.enter_context(patch.object(r, "available_agent", return_value=True))
		self.stack.enter_context(patch.object(ledger, "account_enabled", return_value=True))
		self.stack.enter_context(patch.object(agent, "account_enabled", return_value=True))
		self.stack.enter_context(patch.object(agent, "enabled", return_value=True))

	def test_config_is_opt_in(self):
		with patch(
			"onechat.calling.settings.feature",
			side_effect=lambda account, field: account == "account" and field == "voice_reservation",
		):
			self.assertTrue(r.required("account"))
			self.assertFalse(r.required("other"))
		with patch("onechat.calling.settings.feature", return_value=False):
			self.assertFalse(r.required("account"))

	def test_token_is_random_and_only_digest_persisted(self):
		doc = row()
		result = r.issue(doc, USER, NOW)
		self.assertTrue(result["required"])
		self.assertEqual(result["seconds"], 45)
		self.assertEqual(doc.reservation_digest, r.digest(result["token"]))
		self.assertNotEqual(doc.reservation_digest, result["token"])
		self.assertTrue(r.matches(doc, USER, result["token"], NOW))

	def test_lease_is_capped_by_answer_deadline(self):
		doc = row(answer_deadline=NOW + timedelta(seconds=7))
		result = r.issue(doc, USER, NOW)
		self.assertEqual(result["seconds"], 7)
		self.assertEqual(doc.reservation_until, doc.answer_deadline)

	def test_token_is_bound_to_authenticated_agent(self):
		doc = leased()
		self.assertFalse(r.matches(doc, "other", TOKEN, NOW))
		self.assertFalse(r.matches(doc, USER, "y" * 43, NOW))
		self.assertFalse(r.matches(doc, USER, None, NOW))
		self.assertTrue(r.matches(doc, USER, TOKEN, NOW))

	def test_lease_expires_at_boundary(self):
		doc = leased(reservation_until=NOW)
		self.assertIsNone(r.active_owner(doc, NOW))
		self.assertFalse(r.matches(doc, USER, TOKEN, NOW))

	def test_answer_deadline_overrides_live_lease(self):
		doc = leased(answer_deadline=NOW)
		self.assertFalse(r.is_waiting(doc, NOW))
		self.assertIsNone(r.active_owner(doc, NOW))
		self.assertEqual(r.public_state(doc, USER, NOW), "expired")

	def test_non_waiting_calls_do_not_have_live_leases(self):
		for doc in (leased(status="Connected"), leased(prepared=0), leased(agent=USER)):
			self.assertIsNone(r.active_owner(doc, NOW))

	def test_public_state_does_not_reveal_other_agent(self):
		doc = leased()
		self.assertEqual(r.public_state(doc, USER, NOW), "yours")
		self.assertEqual(r.public_state(doc, "other", NOW), "reserved")
		self.assertEqual(r.public_state(row(), USER, NOW), "waiting")
		self.assertEqual(r.public_state(row(prepared=0), USER, NOW), "preparing")
		self.assertEqual(r.public_state(row(status="Completed"), USER, NOW), "inactive")

	def test_capacity_uses_current_locking_reads(self):
		with (
			patch.object(r.frappe.db, "table_exists", return_value=False),
			patch.object(r.frappe.db, "sql", side_effect=[[("user",)], [], []]) as sql,
		):
			r.ensure_capacity(USER, "call")
			self.assertEqual(sql.call_count, 3)
			self.assertTrue(all("for update" in arg.args[0] for arg in sql.call_args_list))
			self.assertIn("tabUser", sql.call_args_list[0].args[0])
			self.assertEqual(sql.call_args_list[2].args[1], (USER, NOW, NOW, "call"))

	def test_capacity_blocks_internal_session_under_same_user_lock(self):
		with (
			patch.object(r.frappe.db, "table_exists", return_value=True),
			patch.object(r.frappe.db, "sql", side_effect=[[("user",)], [], [], [], [("internal",)]]) as sql,
			self.assertRaises(PermissionError),
		):
			r.ensure_capacity(USER, "call")
		self.assertEqual(sql.call_count, 5)
		self.assertTrue(all("for update" in arg.args[0] for arg in sql.call_args_list))

	def test_capacity_blocks_active_call_and_other_lease(self):
		for results in ([[("user",)], [("active",)]], [[("user",)], [], [("other",)]]):
			with patch.object(r.frappe.db, "sql", side_effect=results), self.assertRaises(PermissionError):
				r.ensure_capacity(USER, "call")

	def test_reserve_rejects_existing_lease_even_same_user(self):
		doc = leased()
		with (
			patch.object(r, "ensure_capacity"),
			patch.object(ledger, "lock", return_value=doc),
			self.assertRaises(PermissionError),
		):
			r.reserve("call")
		doc.save.assert_not_called()

	def test_reserve_respects_visibility(self):
		with (
			patch.object(r, "ensure_capacity"),
			patch.object(ledger, "lock", return_value=row()),
			patch.object(agent, "require_visible", side_effect=PermissionError),
			patch.object(r, "issue") as issue,
		):
			with self.assertRaises(PermissionError):
				r.reserve("call")
			issue.assert_not_called()

	def test_reserve_requires_offer_and_account(self):
		doc = row()
		with (
			patch.object(r, "ensure_capacity"),
			patch.object(ledger, "lock", return_value=doc),
			patch.object(offers, "may_answer", return_value=False),
		):
			with self.assertRaises(PermissionError):
				r.reserve("call")
		with (
			patch.object(r, "ensure_capacity"),
			patch.object(ledger, "lock", return_value=doc),
			patch.object(ledger, "account_enabled", return_value=False),
		):
			with self.assertRaises(PermissionError):
				r.reserve("call")
		doc.save.assert_not_called()

	def test_reserve_persists_lease_and_legacy_returns_no_token(self):
		doc = row()
		with (
			patch.object(r, "ensure_capacity"),
			patch.object(ledger, "lock", return_value=doc),
			patch.object(offers, "may_answer", return_value=True),
			patch.object(r, "required", return_value=False),
		):
			self.assertEqual(r.reserve("call"), {"required": False})
			doc.save.assert_not_called()
		with (
			patch.object(r, "ensure_capacity"),
			patch.object(ledger, "lock", return_value=doc),
			patch.object(offers, "may_answer", return_value=True),
			patch.object(r, "required", return_value=True),
		):
			out = r.reserve("call")
			self.assertTrue(r.matches(doc, USER, out["token"], NOW))
			doc.save.assert_called_once_with(ignore_permissions=True)

	def test_cancel_invalid_token_does_not_release_other_tab(self):
		doc = leased()
		with patch.object(ledger, "lock", return_value=doc):
			self.assertEqual(r.cancel("call", "z" * 43), {"ok": True})
			doc.save.assert_not_called()
			self.assertEqual(doc.reservation_owner, USER)

	def test_cancel_valid_token_clears_and_notifies(self):
		doc = leased()
		with (
			patch.object(ledger, "lock", return_value=doc),
			patch("onechat.calling.notify.incoming") as notify,
		):
			self.assertEqual(r.cancel("call", TOKEN), {"ok": True})
			self.assertIsNone(doc.reservation_digest)
			self.assertIsNone(doc.reservation_until)
			self.assertIsNone(doc.reservation_owner)
			notify.assert_called_once_with(doc)

	def test_expiry_cleanup_does_not_clear_newer_lease(self):
		old = leased(reservation_until=NOW - timedelta(seconds=1))
		new = leased(reservation_until=NOW + timedelta(seconds=20))
		with (
			patch.object(ledger, "enabled", return_value=True),
			patch.object(r.frappe, "get_all", return_value=["old", "new"]),
			patch.object(ledger, "lock", side_effect=[old, new]),
			patch("onechat.calling.notify.incoming") as notify,
			patch.object(r.frappe.db, "commit") as commit,
			patch("onechat.calling.internal_sessions.expire_pending") as expire_internal,
			patch("onechat.calling.outbound_attempts.sweep") as expire_outbound,
		):
			r.expire()
			self.assertIsNone(old.reservation_owner)
			new.save.assert_not_called()
			self.assertEqual(new.reservation_owner, USER)
			notify.assert_called_once_with(old)
			self.assertEqual(commit.call_count, 2)
			expire_internal.assert_called_once_with()
			expire_outbound.assert_called_once_with()

	def test_offer_honors_lease_even_without_rotation(self):
		doc = leased()
		with patch.object(offers, "rotating", return_value=False):
			self.assertTrue(offers.may_answer(doc, USER, NOW))
			self.assertFalse(offers.may_answer(doc, "other", NOW))

	def test_transfer_cannot_immediately_return_to_previous_agent(self):
		doc = row(queue_source="Transfer", last_transfer_agent=USER)
		with (
			patch.object(offers, "rotating", return_value=False),
			patch.object(offers, "required", return_value=False),
		):
			self.assertFalse(offers.may_answer(doc, USER, NOW))
			self.assertTrue(offers.may_answer(doc, "other", NOW))

	def test_answer_refuses_wrong_token_before_media(self):
		doc = leased()
		with (
			patch.object(r, "ensure_capacity"),
			patch.object(agent, "lock", return_value=doc),
			patch.object(agent, "control") as control,
		):
			with self.assertRaises(PermissionError):
				agent.answer("call", "v=0", "z" * 43)
			control.assert_not_called()

	def test_answer_refuses_revoked_availability_before_media(self):
		doc = leased()
		with (
			patch.object(r, "ensure_capacity"),
			patch.object(agent, "lock", return_value=doc),
			patch.object(r, "available_agent", return_value=False),
			patch.object(agent, "control") as control,
		):
			with self.assertRaises(PermissionError):
				agent.answer("call", "v=0", TOKEN)
			control.assert_not_called()

	def test_answer_consumes_lease_and_records_handoff(self):
		doc = leased()
		with (
			patch.object(r, "ensure_capacity"),
			patch.object(agent, "lock", return_value=doc),
			patch.object(agent, "control", side_effect=[{"sdp": "v=0"}, {}]),
			patch.object(agent.frappe.db, "get_value", return_value=None),
		):
			result = agent.answer("call", "v=0", TOKEN)
			self.assertEqual(result["sdp"], "v=0")
			self.assertEqual(doc.agent, USER)
			self.assertEqual(doc.handoff_count, 1)
			self.assertEqual(doc.last_handoff_at, NOW)
			self.assertIsNone(doc.reservation_owner)
			self.assertIsNone(doc.answer_deadline)
			self.assertNotIn("reservation_digest", result["call"])

	def test_slow_media_negotiation_cannot_take_expired_queue(self):
		doc = leased(answer_deadline=NOW + timedelta(seconds=1))
		with (
			patch.object(r, "ensure_capacity"),
			patch.object(agent, "lock", return_value=doc),
			patch.object(agent, "now_datetime", side_effect=[NOW, NOW + timedelta(seconds=2)]),
			patch.object(agent, "control", side_effect=[{"sdp": "v=0"}, {}]) as control,
			patch.object(agent, "send") as send,
		):
			result = agent.answer("call", "v=0", TOKEN)
			self.assertIn("error", result)
			self.assertEqual(doc.status, "Queued")
			self.assertIsNone(doc.reservation_owner)
			self.assertEqual([arg.args[1] for arg in control.call_args_list], ["agent_offer", "detach_agent"])
			send.assert_not_called()

	def test_terminal_webhook_releases_lease(self):
		doc = leased(peer="123456789", call_id="call", ivr_first_prompt_at=NOW)
		event = CallEvent("123", "call", "terminate", "USER_INITIATED", doc.peer, "1")
		with (
			patch.object(ledger, "lock", return_value=doc),
			patch.object(ledger.frappe, "enqueue") as enqueue,
		):
			ledger.record("account", event)
			self.assertEqual(doc.status, "Completed")
			self.assertIsNone(doc.reservation_owner)
			self.assertIsNone(doc.answer_deadline)
			enqueue.assert_called_once()

	def test_history_counts_only_recorded_handoffs(self):
		result = history.summarize(
			[{"status": "Completed", "handoff_count": 2, "transfer_count": 1}, {"status": "Missed"}]
		)
		self.assertEqual(result["handoffs"], 2)
		self.assertEqual(result["transferred_calls"], 1)

	def test_list_capacity_check_is_advisory_not_locking(self):
		with patch.object(r.frappe.db, "sql", side_effect=[[], [("lease",)]]) as sql:
			self.assertEqual(r.capacity_conflict(USER, "", NOW), "leased")
			self.assertTrue(all("for update" not in arg.args[0] for arg in sql.call_args_list))

	def test_call_list_redacts_reservation_owner_and_other_contacts(self):
		first = leased(reservation_owner="other")
		second = row(name="hidden", contact="private")
		third = row(name="open")
		with (
			patch.object(agent.frappe, "get_all", return_value=[first, second, third]),
			patch.object(agent, "visible", side_effect=lambda doc: doc.name != "hidden"),
			patch.object(r, "capacity_conflict", return_value=None),
			patch.object(offers, "may_answer", return_value=True),
		):
			result = agent.calls()
		self.assertEqual([x["name"] for x in result["rows"]], ["call", "open"])
		reserved, waiting = result["rows"]
		self.assertEqual(reserved["reservation_state"], "reserved")
		self.assertFalse(reserved["can_answer"])
		self.assertNotIn("reservation_owner", reserved)
		self.assertNotIn("reservation_digest", reserved)
		self.assertTrue(waiting["can_answer"])
		self.assertEqual(waiting["wait_seconds"], 5)

	def test_other_tab_capacity_hides_answerable_calls(self):
		doc = row()
		with (
			patch.object(agent.frappe, "get_all", return_value=[doc]),
			patch.object(agent, "visible", return_value=True),
			patch.object(r, "capacity_conflict", return_value="leased"),
			patch.object(offers, "may_answer", return_value=True) as offered,
		):
			result = agent.calls()
			self.assertFalse(result["rows"][0]["can_answer"])
			offered.assert_not_called()

	def test_busy_direct_queue_remains_visible_without_answer_permission(self):
		direct = row(name="direct", queue_user=USER, queue_team=None)
		team = row(name="team")
		expired = row(name="expired", queue_user=USER, answer_deadline=NOW)
		other = row(name="other", queue_user="other")
		with (
			patch.object(agent.frappe, "get_all", return_value=[direct, team, expired, other]),
			patch.object(agent, "visible", side_effect=lambda doc: doc.name != "other"),
			patch.object(r, "capacity_conflict", return_value="active"),
			patch.object(offers, "may_answer", return_value=True) as offered,
		):
			items = {item["name"]: item for item in agent.calls()["rows"]}
			self.assertTrue(items["direct"]["waiting_for_you"])
			self.assertFalse(items["direct"]["can_answer"])
			self.assertFalse(items["team"]["waiting_for_you"])
			self.assertFalse(items["expired"]["waiting_for_you"])
			self.assertNotIn("other", items)
			offered.assert_called_once_with(direct, USER, NOW)
		with (
			patch.object(agent.frappe, "get_all", return_value=[direct]),
			patch.object(agent, "visible", return_value=True),
			patch.object(r, "capacity_conflict", return_value=None),
			patch.object(offers, "may_answer", return_value=True),
		):
			item = agent.calls()["rows"][0]
			self.assertTrue(item["can_answer"])
			self.assertFalse(item["waiting_for_you"])

	def test_scheduler_expires_transfers_without_stealing_ivr_fallback(self):
		transfer = leased(name="transfer", queue_source="Transfer", answer_deadline=NOW)
		ivr_wait = leased(name="ivr", queue_source="IVR", answer_deadline=NOW)
		with (
			patch.object(ledger, "enabled", return_value=True),
			patch.object(ledger.frappe, "get_all", side_effect=[[], [], [], ["transfer", "ivr"]]),
			patch.object(ledger, "lock", side_effect=[transfer, ivr_wait]),
			patch.object(ledger.frappe, "enqueue") as enqueue,
			patch.object(ledger.frappe.db, "commit") as commit,
		):
			ledger.expire_calls()
			self.assertEqual(transfer.status, "Missed")
			self.assertIsNone(transfer.reservation_owner)
			self.assertEqual(ivr_wait.status, "Queued")
			ivr_wait.save.assert_not_called()
			enqueue.assert_called_once_with(
				"onechat.calling.ledger.terminate_media",
				name="transfer",
				enqueue_after_commit=True,
				queue="short",
			)
			self.assertEqual(commit.call_count, 2)

	def test_lock_uses_current_document_read(self):
		with (
			patch.object(ledger.frappe.db, "sql", return_value=[("call",)]),
			patch.object(ledger.frappe, "get_doc") as get,
		):
			ledger.lock("call")
			get.assert_called_once_with(ledger.CALL, "call", for_update=True)

	def test_transfer_records_previous_agent_and_deadline(self):
		doc = row(status="Connected", agent=USER, transfer_count=1)
		with (
			patch.object(agent, "lock", return_value=doc),
			patch.object(ivr, "team_allowed", return_value=True),
			patch.object(agent, "has_transfer_target", return_value=True),
			patch.object(agent, "control") as control,
			patch("onechat.calling.notify.incoming"),
		):
			agent.transfer("call", "Billing")
		self.assertEqual(doc.transfer_count, 2)
		self.assertEqual(doc.last_transfer_agent, USER)
		self.assertEqual(doc.queue_source, "Transfer")
		self.assertEqual(doc.answer_deadline, NOW + timedelta(seconds=120))
		control.assert_called_once_with(doc, "detach_agent")

	def test_individual_transfer_retains_provider_leg_and_sets_exclusive_target(self):
		doc = row(status="Connected", agent=USER, transfer_count=0)
		with (
			patch.object(agent, "lock", return_value=doc),
			patch.object(agent, "individual_transfer_allowed", return_value=True),
			patch.object(agent, "control") as control,
			patch("onechat.calling.notify.incoming") as notify,
		):
			self.assertEqual(agent.transfer("call", target_user="other@example.test"), {"ok": True})
			control.assert_called_once_with(doc, "detach_agent")
			notify.assert_called_once_with(doc)
		self.assertEqual(doc.queue_user, "other@example.test")
		self.assertIsNone(doc.queue_team)
		self.assertIsNone(doc.agent)
		self.assertEqual(doc.status, "Queued")
		self.assertEqual(doc.answer_deadline, NOW + timedelta(seconds=120))
		self.assertEqual(doc.last_transfer_agent, USER)

	def test_transfer_unauthorized_or_ambiguous_never_detaches(self):
		doc = row(status="Connected", agent=USER)
		with (
			patch.object(agent, "lock", return_value=doc),
			patch.object(agent, "individual_transfer_allowed", return_value=False),
			patch.object(agent, "control") as control,
		):
			for args in (
				{"target_user": "other@example.test"},
				{"team": "T", "target_user": "other@example.test"},
				{},
			):
				with self.assertRaises(PermissionError):
					agent.transfer("call", **args)
			control.assert_not_called()
