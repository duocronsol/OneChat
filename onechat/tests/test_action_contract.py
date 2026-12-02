from unittest import TestCase

from onechat.inbox.action_contract import ActionError, ActionField, ActionSpec


class TestConversationActionContract(TestCase):
	def setUp(self):
		self.spec = ActionSpec("create_followup", "Create follow-up", (ActionField("subject", "Subject", max_length=140),))

	def test_valid_text(self):
		self.assertEqual(self.spec.validate({"subject": "  Review ticket  "}), {"subject": "Review ticket"})

	def test_required(self):
		with self.assertRaises(ActionError):
			self.spec.validate({"subject": " "})

	def test_unknown_fields_rejected(self):
		for key in ("method", "url", "script", "contact"):
			with self.subTest(key=key), self.assertRaises(ActionError):
				self.spec.validate({"subject": "Review ticket", key: "untrusted"})

	def test_type_and_length(self):
		for value in ([], {}, 123, "x" * 141):
			with self.subTest(value=value), self.assertRaises(ActionError):
				self.spec.validate({"subject": value})

	def test_public_schema_has_no_executable_data(self):
		self.assertEqual(set(self.spec.public()), {"key", "label", "fields"})

	def test_duplicate_fields(self):
		with self.assertRaises(ActionError):
			ActionSpec("duplicate", "Duplicate", (ActionField("a", "A"), ActionField("a", "A")))
