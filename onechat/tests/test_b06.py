import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from onechat.calling import history, ivr, revisions, simulator
from onechat.calling.graph import GraphError
from onechat.tests.test_ivr_staging import graph


class TestRevisionAndSimulation(TestCase):
	def test_revision_key_is_stable_and_scoped(self):
		self.assertEqual(revisions.key("a", 1), revisions.key("a", 1))
		self.assertNotEqual(revisions.key("a", 1), revisions.key("a", 2))
		self.assertNotEqual(revisions.key("a", 1), revisions.key("b", 1))

	def test_revision_key_rejects_bad_revision(self):
		for value in (0, -1, True, "1"):
			with self.assertRaises(ValueError):
				revisions.key("a", value)

	def test_archive_has_deterministic_key_and_checksum(self):
		doc = SimpleNamespace(
			name="a",
			published_version=2,
			published_json=json.dumps(graph()),
			published_by="user",
			published_at="2026-12-02",
		)
		row = MagicMock()
		with (
			patch.object(revisions.frappe.db, "exists", return_value=False),
			patch.object(revisions.frappe, "get_doc", return_value=row) as get,
		):
			revisions.archive(doc)
			data = get.call_args.args[0]
			self.assertEqual(data["revision_key"], revisions.key("a", 2))
			self.assertEqual(data["definition_hash"], revisions.digest(doc.published_json))
			self.assertTrue(row.flags.onechat_archive)
			row.insert.assert_called_once_with(ignore_permissions=True)

	def test_archive_existing_is_idempotent(self):
		doc = SimpleNamespace(name="a", published_version=2, published_json=json.dumps(graph()))
		with (
			patch.object(revisions.frappe.db, "exists", return_value=True),
			patch.object(revisions.frappe.db, "get_value", return_value=revisions.digest(doc.published_json)),
			patch.object(revisions.frappe, "get_doc") as get,
		):
			revisions.archive(doc)
			get.assert_not_called()

	def test_archive_rejects_different_content_for_same_key(self):
		doc = SimpleNamespace(name="a", published_version=2, published_json=json.dumps(graph()))
		with (
			patch.object(revisions.frappe.db, "exists", return_value=True),
			patch.object(revisions.frappe.db, "get_value", return_value="mismatch"),
			patch.object(revisions.frappe, "throw", side_effect=ValueError),
		):
			with self.assertRaises(ValueError):
				revisions.archive(doc)

	def test_definition_refuses_corruption(self):
		row = SimpleNamespace(definition=json.dumps(graph()), definition_hash="wrong")
		with self.assertRaises(ValueError):
			revisions.definition(row)
		row.definition_hash = revisions.digest(row.definition)
		self.assertEqual(revisions.definition(row), row.definition)

	def run_sim(self, outcomes, data=None, resolve=lambda _: None):
		return simulator.simulate_graph(
			data or graph(), outcomes, datetime(2026, 12, 2, 12, tzinfo=timezone.utc), resolve, lambda _: True
		)

	def test_simulator_pauses_at_connected_menu_options(self):
		res = self.run_sim([])
		self.assertEqual(res["status"], "waiting")
		self.assertEqual(res["options"], ["digit:1", "max_retries"])
		self.assertEqual(res["trace"], [{"node": "menu", "type": "menu"}])

	def test_simulator_transfer_handoff_matches_runner(self):
		res = self.run_sim(["digit:1", "completed"])
		self.assertEqual(res["status"], "handed_off")
		self.assertEqual([x["type"] for x in res["trace"]], ["menu", "transfer"])

	def test_simulator_no_answer_fallback(self):
		res = self.run_sim(["digit:1", "no_answer"])
		self.assertEqual(res["status"], "ended")
		self.assertEqual([x["type"] for x in res["trace"]], ["menu", "transfer", "hangup"])

	def test_simulator_refuses_unconnected_digit(self):
		with self.assertRaises(GraphError):
			self.run_sim(["digit:9"])

	def test_simulator_retries_exhausted(self):
		res = self.run_sim(["max_retries"])
		self.assertEqual([x["type"] for x in res["trace"]], ["menu", "hangup"])

	def test_simulator_linked_flow(self):
		data = {
			"version": 2,
			"entry_node": "jump",
			"nodes": [{"id": "jump", "type": "goto_flow", "config": {"flow": "next"}}],
			"edges": [],
		}
		res = self.run_sim([], data, lambda name: graph() if name == "next" else None)
		self.assertEqual(res["status"], "waiting")
		self.assertEqual([row["type"] for row in res["trace"]], ["goto_flow", "menu"])

	def test_simulator_link_cycle_bounded(self):
		data = {
			"version": 2,
			"entry_node": "jump",
			"nodes": [{"id": "jump", "type": "goto_flow", "config": {"flow": "next"}}],
			"edges": [],
		}
		res = self.run_sim([], data, lambda _: data)
		self.assertEqual(res["status"], "limited")
		self.assertEqual(res["reason"], "flow_jump_limit")

	def test_simulator_clock_requires_timezone(self):
		self.assertEqual(simulator.clock_value("2026-12-02T12:00:00Z").tzinfo, timezone.utc)
		with self.assertRaises(GraphError):
			simulator.clock_value("2026-12-02T12:00:00")

	def test_simulator_outcomes_are_bounded(self):
		for data in ("{}", "[1]", json.dumps(["x"] * 101), "x" * 4097):
			with self.assertRaises(GraphError):
				simulator.parse_outcomes(data)

	def test_frozen_graph_contains_revision(self):
		from onechat.calling import unified

		value = graph()
		value["published_version"] = 7
		with (
			patch.object(unified, "published_graph", return_value=value),
			patch.object(ivr, "team_allowed", return_value=True),
		):
			self.assertEqual(ivr.snapshot("a", "native:root")["native:root"]["published_version"], 7)

	def test_journey_does_not_leak_payload(self):
		doc = SimpleNamespace(
			ivr_trace=json.dumps(["menu", {"secret": "123"}, "digit:9", "hangup"]),
			status="Completed",
			ivr_flow="root",
			ivr_revision=2,
		)
		with (
			patch.object(history, "guard"),
			patch.object(history.frappe, "get_doc", return_value=doc),
			patch.object(history, "history_access", return_value=True) as visible,
		):
			result = history.journey("call")
			visible.assert_called_once_with(doc, history.frappe.session.user)
			self.assertEqual(result["steps"], ["menu", "hangup"])
			self.assertEqual(result["revision"], 2)

	def test_journey_requires_visibility(self):
		with (
			patch.object(history, "guard"),
			patch.object(history.frappe, "get_doc", return_value=SimpleNamespace()),
			patch.object(history, "history_access", return_value=False),
		):
			with self.assertRaises(history.frappe.PermissionError):
				history.journey("call")

	def test_lock_current_rejects_stale_revision(self):
		with (
			patch.object(revisions.frappe.db, "sql", return_value=[("new",)]) as sql,
			patch.object(revisions.frappe, "throw", side_effect=ValueError),
		):
			with self.assertRaises(ValueError):
				revisions.lock_current("root", "old")
			revisions.lock_current("root", "new")
			self.assertIn("for update", sql.call_args.args[0])

	def test_simulator_traces_business_hours(self):
		data = {
			"version": 2,
			"entry_node": "time",
			"nodes": [
				{
					"id": "time",
					"type": "timing",
					"config": {"timezone": "UTC", "days": [2], "start": "09:00", "end": "18:00"},
				},
				{"id": "yes", "type": "hangup", "config": {}},
				{"id": "no", "type": "hangup", "config": {}},
			],
			"edges": [
				{"from": "time", "to": "yes", "condition": "in_hours"},
				{"from": "time", "to": "no", "condition": "out_of_hours"},
			],
		}
		result = self.run_sim([], data)
		self.assertEqual(
			result["trace"], [{"type": "timing", "node": "time"}, {"type": "hangup", "node": "yes"}]
		)
