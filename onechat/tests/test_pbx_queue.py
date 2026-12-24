"""Queue and extension routing regression tests; no media or provider I/O."""

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from onechat.calling import agent, direct_agent, extensions, ivr, settings, unified
from onechat.calling import queue_redirect as q
from onechat.calling import reservations as r
from onechat.calling.graph import GraphError
from onechat.calling.runner import run_graph
from onechat.calling.simulator import simulate_graph
from onechat.tests import test_b07 as base
from onechat.tests.test_b07 import NOW, USER, row
from onechat.tests.test_ivr_runner import Fake
from onechat.tests.test_unified_voice import edge, node

OTHER = "other@example.test"
THIRD = "third@example.test"


class TestRedirect(TestCase):
	setUp = base.TestReservations.setUp

	def fixture(self, **kwargs):
		return row(queue_user=USER, queue_team=None, **kwargs)

	def test_redirect_keeps_original_deadline_and_provider_leg(self):
		doc = self.fixture(assign_on_connect=1)
		original = (doc.queue_since, doc.answer_deadline, doc.queue_source, doc.provider_accepted)
		with (
			patch.object(q, "ready", return_value=True),
			patch.object(q, "account_enabled", return_value=True),
			patch.object(q, "now_datetime", return_value=NOW),
			patch.object(q, "lock", return_value=doc),
			patch.object(r, "lock_user"),
			patch.object(q, "allowed_agent", return_value=True),
			patch("onechat.calling.notify.incoming") as notify,
			patch.object(agent, "control") as media,
		):
			self.assertEqual(q.redirect("call", "agent", OTHER), {"ok": True})
			self.assertEqual(doc.queue_user, OTHER)
			self.assertIsNone(doc.queue_team)
			self.assertEqual(doc.assign_on_connect, 0)
			self.assertEqual(
				original, (doc.queue_since, doc.answer_deadline, doc.queue_source, doc.provider_accepted)
			)
			self.assertEqual(q.audit(doc)[0]["from"], USER)
			self.assertFalse(q.can_redirect(doc, USER, NOW))
			self.assertTrue(q.can_redirect(doc, OTHER, NOW))
			notify.assert_called_once_with(doc)
			media.assert_not_called()
			self.assertFalse(r.eligible_for_transfer(doc, USER))
			self.assertTrue(r.eligible_for_transfer(doc, OTHER))

	def test_redirect_team_excludes_previous_agent_in_this_queue_epoch(self):
		doc = self.fixture()
		with (
			patch.object(q, "ready", return_value=True),
			patch.object(q, "account_enabled", return_value=True),
			patch.object(q, "now_datetime", return_value=NOW),
			patch.object(q, "lock", return_value=doc),
			patch.object(r, "lock_user"),
			patch.object(q, "allowed_team", return_value=True),
			patch("onechat.calling.notify.incoming"),
		):
			q.redirect("call", "team", "Support")
			self.assertIsNone(doc.queue_user)
			self.assertEqual(doc.queue_team, "Support")
			self.assertFalse(r.eligible_for_transfer(doc, USER))
			self.assertTrue(r.eligible_for_transfer(doc, OTHER))
			doc.queue_since = NOW + timedelta(seconds=1)
			self.assertTrue(r.eligible_for_transfer(doc, USER))

	def test_redirect_denies_expired_leased_non_target_and_unaccepted(self):
		with (
			patch.object(q, "ready", return_value=True),
			patch.object(q, "account_enabled", return_value=True),
		):
			for doc in [
				self.fixture(answer_deadline=NOW),
				self.fixture(reservation_owner=USER, reservation_until=NOW + timedelta(seconds=2)),
				self.fixture(provider_accepted=0),
				self.fixture(status="Connected"),
				self.fixture(queue_redirect_log="bad JSON"),
				self.fixture(queue_redirect_log=json.dumps([{}] * q.MAX_REDIRECTS)),
			]:
				self.assertFalse(q.can_redirect(doc, USER, NOW))
			self.assertFalse(q.can_redirect(self.fixture(), OTHER, NOW))
		with patch.object(q, "ready", return_value=False):
			self.assertFalse(q.can_redirect(self.fixture(), USER, NOW))

	def test_redirect_validates_target_and_never_calls_media(self):
		doc = self.fixture()
		with (
			patch.object(q, "ready", return_value=True),
			patch.object(q, "account_enabled", return_value=True),
			patch.object(q, "now_datetime", return_value=NOW),
			patch.object(q, "lock", return_value=doc),
			patch.object(r, "lock_user"),
			patch.object(q, "allowed_agent", return_value=False),
			patch("onechat.calling.notify.incoming") as notify,
		):
			with self.assertRaises(PermissionError):
				q.redirect("call", "agent", OTHER)
			with self.assertRaises(PermissionError):
				q.redirect("call", "nonsense", OTHER)
			self.assertEqual(doc.queue_user, USER)
			doc.save.assert_not_called()
			notify.assert_not_called()

	def test_personal_queue_survives_general_limit_and_is_deduplicated(self):
		direct = self.fixture(name="personal")
		other = row(name="other")
		with (
			patch.object(agent.frappe, "get_all", side_effect=[[other], [direct]]),
			patch.object(agent, "visible", return_value=True),
			patch.object(r, "capacity_conflict", return_value="active"),
			patch("onechat.calling.inbound_switch.enabled", return_value=False),
			patch("onechat.calling.offers.may_answer", return_value=True),
		):
			result = agent.calls()["rows"]
			self.assertEqual([item["name"] for item in result], ["personal", "other"])
			self.assertTrue(result[0]["directed_to_me"])
			self.assertFalse(result[0]["can_answer"])
		with (
			patch.object(agent.frappe, "get_all", side_effect=[[direct, other], [direct]]),
			patch.object(agent, "visible", return_value=True),
			patch.object(r, "capacity_conflict", return_value=None),
			patch("onechat.calling.offers.may_answer", return_value=True),
		):
			self.assertEqual(len(agent.calls()["rows"]), 2)
		with (
			patch.object(agent.frappe, "get_all", return_value=[direct]) as fetch,
			patch.object(agent, "visible", return_value=True),
			patch.object(r, "capacity_conflict", return_value=None),
			patch("onechat.calling.offers.may_answer", return_value=True),
		):
			with patch.object(agent.visibility, "check") as scope:
				agent.calls(contact="contact")
				scope.assert_called_once_with("contact")
			fetch.assert_called_once()
		with (
			patch.object(agent.visibility, "check", side_effect=PermissionError),
			patch.object(agent.frappe, "get_all") as fetch,
		):
			with self.assertRaises(PermissionError):
				agent.calls(contact="contact")
			fetch.assert_not_called()

	def test_destinations_require_scope_and_no_cycle(self):
		doc = self.fixture()
		with (
			patch("onechat.calling.route_access.destination_allowed", return_value=True),
			patch.object(direct_agent, "registered", return_value=True),
		):
			self.assertTrue(q.allowed_agent(doc, OTHER, []))
			self.assertFalse(q.allowed_agent(doc, USER, []))
			self.assertFalse(q.allowed_agent(doc, OTHER, [{"from": OTHER, "epoch": str(doc.queue_since)}]))
			with patch("onechat.calling.route_access.destination_allowed", return_value=False):
				self.assertFalse(q.allowed_agent(doc, OTHER, []))


def canvas():
	return {
		"nodes": [
			node("start", "voice_call_trigger"),
			node(
				"extension",
				"voice_dial_extension",
				prompt="Dial extension",
				timeout=3,
				retries=0,
				queue_timeout=5,
			),
			node("end", "voice_hangup", prompt="Unavailable"),
		],
		"edges": [
			edge("start", "extension"),
			edge("extension", "end", "max_retries"),
			edge("extension", "end", "no_answer"),
		],
	}


def compile(g=None):
	return unified.compile_graph(g or canvas(), lambda _: True, lambda _: True)


class TestExtensionRoute(TestCase):
	def test_compile_and_validate_fallback(self):
		self.assertEqual(compile()["nodes"][0]["type"], "dial_extension")
		for bad in (0, 121, True, "10"):
			g = canvas()
			g["nodes"][1]["data"]["config"]["queue_timeout"] = bad
			with self.assertRaises(GraphError):
				compile(g)
		g = canvas()
		g["edges"].pop()
		with self.assertRaises(GraphError):
			compile(g)
		g = canvas()
		g["nodes"][1]["data"]["config"]["user"] = USER
		with self.assertRaises(GraphError):
			compile(g)

	def test_simulation_never_accepts_real_digits(self):
		g = compile()
		args = (datetime.now(timezone.utc), lambda _: None, lambda _: True)
		self.assertEqual(simulate_graph(g, [], *args)["options"], ["completed", "no_answer", "max_retries"])
		self.assertEqual(simulate_graph(g, ["completed"], *args)["status"], "handed_off")
		for outcome in ("no_answer", "max_retries"):
			self.assertEqual(simulate_graph(g, [outcome], *args)["status"], "ended")
		with self.assertRaises(GraphError):
			simulate_graph(g, ["2345"], *args)

	def test_runtime_exact_extension_and_busy_no_answer(self):
		for claim in (True, False):
			fake = Fake("2345", claim=claim)
			fake.queue_extension = MagicMock(return_value=True)
			self.assertEqual(
				run_graph(compile(), fake, clock=fake.clock, sleep=fake.sleep),
				"handed_off" if claim else "ended",
			)
			fake.queue_extension.assert_called_once_with("2345", 5)
			self.assertNotIn("2345", str(fake.events))
			self.assertEqual(("unqueue",) in fake.events, not claim)

	def test_runtime_invalid_and_disabled_route_fall_back(self):
		for value in ("123", "12345", "*2345", "2345#"):
			fake = Fake(value)
			fake.queue_extension = MagicMock(return_value=True)
			self.assertEqual(run_graph(compile(), fake, clock=fake.clock, sleep=fake.sleep), "ended")
			fake.queue_extension.assert_not_called()
		fake = Fake("2345")
		fake.queue_extension = MagicMock(return_value=False)
		self.assertEqual(run_graph(compile(), fake, clock=fake.clock, sleep=fake.sleep), "ended")
		self.assertNotIn(("unqueue",), fake.events)

	def test_extension_lookup_exact_and_opted_in(self):
		with (
			patch.object(extensions.frappe.db, "table_exists", return_value=True),
			patch.object(extensions.frappe.db, "has_column", return_value=True),
			patch.object(extensions.frappe.db, "get_value", return_value=OTHER) as get,
		):
			self.assertEqual(extensions.external_target("2345"), OTHER)
			get.assert_called_once_with(
				extensions.DOCTYPE, {"extension": "2345", "external_dialable": 1}, "user", for_update=True
			)
			get.reset_mock()
			for invalid in ("1234", "234", "23456", " 2345", 2345):
				self.assertIsNone(extensions.external_target(invalid))
			get.assert_not_called()
		with (
			patch.object(extensions.frappe.db, "table_exists", return_value=True),
			patch.object(extensions.frappe.db, "has_column", return_value=False),
		):
			self.assertIsNone(extensions.external_target("2345"))

	def test_transport_requires_matched_contact_and_routes_only_resolved_user(self):
		doc = row(status="IVR")
		transport = object.__new__(ivr.Transport)
		transport.name = "call"
		transport.queue_user = MagicMock(return_value=True)
		with (
			patch.object(ivr, "lock", return_value=doc),
			patch.object(extensions, "external_target", return_value=OTHER),
		):
			self.assertTrue(transport.queue_extension("2345", 10))
			transport.queue_user.assert_called_once_with(OTHER, 10)
		doc.contact = None
		transport.queue_user.reset_mock()
		with (
			patch.object(ivr, "lock", return_value=doc),
			patch.object(extensions, "external_target") as resolve,
		):
			self.assertFalse(transport.queue_extension("2345", 10))
			resolve.assert_not_called()
			transport.queue_user.assert_not_called()
