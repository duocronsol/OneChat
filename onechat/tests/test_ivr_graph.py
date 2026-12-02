from copy import deepcopy
from unittest import TestCase

from onechat.calling.graph import GraphError, validate_graph


def sample():
	return {
		"version": 2,
		"entry_node": "welcome",
		"nodes": [
			{"id": "welcome", "type": "greeting", "config": {}},
			{"id": "menu", "type": "menu", "config": {}},
			{"id": "team", "type": "transfer", "config": {}},
			{"id": "end", "type": "hangup", "config": {}},
		],
		"edges": [
			{"from": "welcome", "to": "menu", "condition": "default"},
			{"from": "menu", "to": "team", "condition": "digit:1"},
			{"from": "menu", "to": "end", "condition": "max_retries"},
		],
	}


class TestIVRGraph(TestCase):
	def test_valid_graph_does_not_mutate(self):
		graph = sample()
		original = deepcopy(graph)
		self.assertIs(validate_graph(graph), graph)
		self.assertEqual(graph, original)

	def test_invalid_version_and_entry(self):
		for key, value in (("version", 1), ("entry_node", "missing"), ("entry_node", [])):
			with self.subTest(key=key, value=value), self.assertRaises(GraphError):
				validate_graph({**sample(), key: value})

	def test_duplicate_node(self):
		graph = sample()
		graph["nodes"].append(graph["nodes"][0])
		with self.assertRaises(GraphError):
			validate_graph(graph)

	def test_unknown_node(self):
		graph = sample()
		graph["nodes"][0]["type"] = "python"
		with self.assertRaises(GraphError):
			validate_graph(graph)

	def test_dangling_edge(self):
		graph = sample()
		graph["edges"][0]["to"] = "missing"
		with self.assertRaises(GraphError):
			validate_graph(graph)

	def test_duplicate_output(self):
		graph = sample()
		graph["edges"].append({"from": "menu", "to": "end", "condition": "digit:1"})
		with self.assertRaises(GraphError):
			validate_graph(graph)

	def test_invalid_menu_digit(self):
		graph = sample()
		graph["edges"][1]["condition"] = "digit:12"
		with self.assertRaises(GraphError):
			validate_graph(graph)

	def test_terminal_edge(self):
		graph = sample()
		graph["edges"].append({"from": "end", "to": "welcome"})
		with self.assertRaises(GraphError):
			validate_graph(graph)

	def test_unreachable_node(self):
		graph = sample()
		graph["nodes"].append({"id": "orphan", "type": "hangup"})
		with self.assertRaises(GraphError):
			validate_graph(graph)

	def test_retry_loop_with_exit(self):
		graph = sample()
		graph["edges"].append({"from": "menu", "to": "menu", "condition": "default"})
		self.assertIs(validate_graph(graph), graph)

	def test_no_exit(self):
		graph = {
			"version": 2,
			"entry_node": "menu",
			"nodes": [{"id": "menu", "type": "menu"}],
			"edges": [{"from": "menu", "to": "menu", "condition": "default"}],
		}
		with self.assertRaises(GraphError):
			validate_graph(graph)

	def test_malformed_config(self):
		graph = sample()
		graph["nodes"][0]["config"] = []
		with self.assertRaises(GraphError):
			validate_graph(graph)
