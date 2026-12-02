from datetime import datetime, timezone
from unittest import TestCase

from onechat.calling.graph import GraphError
from onechat.calling.runtime import Interpreter, in_hours
from onechat.calling.publish import parse_graph, validate_publish
from onechat.tests.test_ivr_graph import sample


class TestIVRRuntime(TestCase):
	def clock(self):
		return datetime(2026, 12, 2, 12, tzinfo=timezone.utc)

	def test_menu_transfer(self):
		engine = Interpreter(sample(), self.clock)
		self.assertEqual(engine.next_effect()["type"], "greeting")
		self.assertIs(engine.next_effect(), engine.next_effect())
		engine.advance()
		self.assertEqual(engine.next_effect()["type"], "menu")
		engine.advance("digit:1")
		self.assertEqual(engine.next_effect()["type"], "transfer")
		engine.advance("completed")
		self.assertEqual(engine.next_effect()["type"], "hangup")
		engine.advance()
		self.assertIsNone(engine.next_effect())

	def test_unknown_outcome(self):
		engine = Interpreter(sample(), self.clock)
		engine.next_effect()
		with self.assertRaises(GraphError):
			engine.advance("digit:1")

	def test_retry_budget(self):
		graph = sample()
		graph["edges"].append({"from": "menu", "to": "menu", "condition": "default"})
		engine = Interpreter(graph, self.clock)
		for _ in range(100):
			engine.next_effect()
			engine.advance()
		self.assertEqual(engine.next_effect()["reason"], "step_limit")

	def test_overnight(self):
		cfg = {"timezone": "UTC", "start": "22:00", "end": "06:00", "days": [1]}
		self.assertTrue(in_hours(cfg, datetime(2026, 12, 2, 2, tzinfo=timezone.utc)))
		self.assertFalse(in_hours(cfg, self.clock()))

	def test_bad_timing(self):
		with self.assertRaises(GraphError):
			in_hours({"timezone": "not/a/zone"}, self.clock())

	def test_publish(self):
		graph = sample()
		graph["nodes"][0]["config"] = {"prompt": "Welcome"}
		graph["nodes"][1]["config"] = {"prompt": "Press one"}
		graph["nodes"][2]["config"] = {"team": "Support"}
		self.assertIs(validate_publish(graph, lambda name: name == "Support", lambda _: False), graph)
		with self.assertRaises(GraphError):
			validate_publish(graph, lambda _: False, lambda _: False)

	def test_invalid_json(self):
		with self.assertRaises(GraphError):
			parse_graph("{")
