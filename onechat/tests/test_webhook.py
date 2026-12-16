import hashlib
import hmac
from unittest.mock import MagicMock, call, patch

import frappe

from onechat.tests.compat import IntegrationTestCase, UnitTestCase
from onechat.whatsapp import webhook


class TestWebhookParsing(UnitTestCase):
	def test_changes_yields_every_event_with_entry_id(self):
		payload = {
			"entry": [
				{"id": "waba-1", "changes": [{"field": "messages"}, {"field": "messages"}]},
				{"id": "waba-2", "changes": [{"field": "account_update"}]},
			]
		}

		result = list(webhook.changes(payload))

		self.assertEqual(len(result), 3)
		self.assertEqual(result[2], ("waba-2", {"field": "account_update"}))

	def test_changes_accepts_single_entry_object(self):
		payload = {"entry": {"id": "waba-1", "changes": [{"field": "messages"}]}}

		self.assertEqual(len(list(webhook.changes(payload))), 1)

	def test_failure_reason_includes_code_and_details(self):
		status = {
			"errors": [
				{
					"code": 131047,
					"title": "Re-engagement message",
					"error_data": {"details": "More than 24 hours have passed."},
				}
			]
		}

		self.assertEqual(
			webhook.failure_reason(status),
			"Re-engagement message (131047): More than 24 hours have passed.",
		)

	def test_failure_reason_without_errors(self):
		self.assertIsNone(webhook.failure_reason({"status": "failed"}))


class TestWebhookSignature(UnitTestCase):
	body = b'{"entry": []}'

	def sign(self, secret):
		return "sha256=" + hmac.new(secret.encode(), self.body, hashlib.sha256).hexdigest()

	def check(self, secrets, header):
		request = MagicMock()
		request.get_data.return_value = self.body
		with (
			patch.object(webhook, "app_secrets", return_value=secrets),
			patch.object(webhook.frappe, "get_request_header", return_value=header),
			patch.object(webhook.frappe, "request", request, create=True),
		):
			return webhook.signed()

	def test_rejects_without_configured_secret(self):
		with patch.object(webhook.frappe, "log_error"):
			self.assertFalse(self.check(set(), self.sign("s3cret")))

	def test_accepts_valid_signature(self):
		self.assertTrue(self.check({"s3cret"}, self.sign("s3cret")))

	def test_rejects_wrong_signature(self):
		self.assertFalse(self.check({"s3cret"}, self.sign("other")))

	def test_rejects_missing_signature(self):
		self.assertFalse(self.check({"s3cret"}, None))


class TestWebhookSavepoints(UnitTestCase):
	def test_nested_handlers_use_unique_savepoints(self):
		with (
			patch.object(webhook.frappe, "generate_hash", side_effect=["outer", "inner"]),
			patch.object(webhook.frappe, "logger", return_value=MagicMock()),
			patch.object(webhook.frappe.db, "savepoint") as savepoint,
		):
			webhook.safely(lambda value: webhook.safely(lambda nested: None, value), {"field": "messages"})

		self.assertEqual(
			savepoint.call_args_list,
			[call("onechat_webhook_outer"), call("onechat_webhook_inner")],
		)

	def test_rollback_failure_does_not_mask_original_error(self):
		with (
			patch.object(webhook.frappe, "generate_hash", return_value="test"),
			patch.object(webhook.frappe, "logger", return_value=MagicMock()),
			patch.object(webhook.frappe.db, "savepoint"),
			patch.object(
				webhook.frappe.db,
				"rollback",
				side_effect=[RuntimeError("savepoint missing"), RuntimeError("rollback failed")],
			) as rollback,
			patch.object(
				webhook.frappe,
				"get_traceback",
				side_effect=["original traceback", "savepoint rollback traceback", "full rollback traceback"],
			),
			patch.object(webhook.frappe, "log_error") as log_error,
		):
			webhook.safely(lambda value: (_ for _ in ()).throw(ValueError("original")), {"id": "test"})

		self.assertEqual(rollback.call_count, 2)
		message = log_error.call_args.kwargs["message"]
		self.assertIn("original traceback", message)
		self.assertIn("savepoint rollback traceback", message)
		self.assertIn("full rollback traceback", message)


class TestMessageStatusConcurrency(UnitTestCase):
	def test_status_update_locks_and_refreshes_message_before_save(self):
		modified = frappe.utils.get_datetime("2026-12-16 12:00:00")
		row = frappe._dict(name="MSG-1", modified=modified, status="sent", message_id="wamid.test")
		doc = frappe._dict(row)
		doc.save = MagicMock()

		with (
			patch.object(webhook.frappe.db, "sql", return_value=[row]) as select,
			patch.object(webhook.frappe, "get_doc", return_value=doc),
			patch.object(webhook, "record_pricing", return_value=False),
			patch.object(webhook, "announce") as announce,
		):
			webhook.update_message_status({"id": "wamid.test", "status": "delivered"})

		self.assertIn("FOR UPDATE", select.call_args.args[0].upper())
		self.assertEqual(select.call_args.args[1], ("wamid.test",))
		self.assertEqual(doc._original_modified, modified)
		self.assertEqual(doc.status, "delivered")
		doc.save.assert_called_once_with(ignore_permissions=True)
		announce.assert_not_called()

	def test_status_update_does_not_regress_newer_status(self):
		modified = frappe.utils.get_datetime("2026-12-16 12:00:00")
		row = frappe._dict(name="MSG-2", modified=modified, status="read", message_id="wamid.read")
		doc = frappe._dict(row)
		doc.save = MagicMock()

		with (
			patch.object(webhook.frappe.db, "sql", return_value=[row]),
			patch.object(webhook.frappe, "get_doc", return_value=doc),
			patch.object(webhook, "record_pricing", return_value=False),
		):
			webhook.update_message_status({"id": "wamid.read", "status": "delivered"})

		self.assertEqual(doc.status, "read")
		doc.save.assert_not_called()

	def test_unknown_status_message_is_ignored_without_loading_doc(self):
		with (
			patch.object(webhook.frappe.db, "sql", return_value=[]),
			patch.object(webhook.frappe, "get_doc") as get_doc,
		):
			webhook.update_message_status({"id": "wamid.missing", "status": "read"})

		get_doc.assert_not_called()


class TestMessageStatus(IntegrationTestCase):
	account = "OneChat Test Account"

	def setUp(self):
		if not frappe.db.exists("OneChat Account", self.account):
			frappe.get_doc(
				{
					"doctype": "OneChat Account",
					"name": self.account,
					"account_name": self.account,
					"status": "Active",
				}
			).db_insert()

	def make_message(self, status):
		doc = frappe.get_doc(
			{
				"doctype": "OneChat Message",
				"type": "Outgoing",
				"whatsapp_account": self.account,
				"to": "919999999999",
				"message": "Test",
				"content_type": "text",
				"message_type": "Manual",
				"name": frappe.generate_hash(length=10),
				"message_id": f"wamid.{frappe.generate_hash(length=12)}",
				"status": status,
			}
		)
		doc.db_insert()
		return doc

	def status_of(self, doc):
		return frappe.db.get_value("OneChat Message", doc.name, ["status", "error_message"], as_dict=True)

	def test_status_moves_forward(self):
		doc = self.make_message("sent")

		webhook.update_message_status({"id": doc.message_id, "status": "read"})

		self.assertEqual(self.status_of(doc).status, "read")

	def test_status_never_moves_backward(self):
		doc = self.make_message("read")

		webhook.update_message_status({"id": doc.message_id, "status": "delivered"})

		self.assertEqual(self.status_of(doc).status, "read")

	def test_failed_status_stores_reason(self):
		doc = self.make_message("sent")

		webhook.update_message_status(
			{
				"id": doc.message_id,
				"status": "failed",
				"errors": [{"code": 131026, "title": "Message undeliverable"}],
			}
		)

		row = self.status_of(doc)
		self.assertEqual(row.status, "failed")
		self.assertEqual(row.error_message, "Message undeliverable (131026)")

	def test_unknown_message_is_ignored(self):
		webhook.update_message_status({"id": "wamid.unknown", "status": "read"})


class TestIncomingMedia(UnitTestCase):
	def test_voice_note_saved_as_private_attachment(self):
		doc = MagicMock(name="message")
		doc.name = "message"
		file = MagicMock()
		file.save.return_value.file_url = "/private/files/voice.ogg"
		with (
			patch.object(webhook, "insert", return_value=doc),
			patch.object(webhook, "download_media", return_value=(b"audio", "audio/ogg")),
			patch.object(webhook.frappe, "get_doc", return_value=file) as create,
			patch.object(webhook.frappe.db, "savepoint"),
		):
			webhook.receive_media({"type":"audio","audio":{"id":"media","filename":"voice.ogg"}}, {}, MagicMock())
			self.assertEqual(create.call_args.args[0]["is_private"], 1)
			self.assertEqual(create.call_args.args[0]["attached_to_name"], "message")
			self.assertEqual(doc.attach, "/private/files/voice.ogg")

	def test_attachment_failure_keeps_incoming_message(self):
		doc = MagicMock()
		doc.name = "message"
		with (
			patch.object(webhook, "insert", return_value=doc) as insert,
			patch.object(webhook, "download_media", side_effect=PermissionError),
			patch.object(webhook.frappe.db, "savepoint"),
			patch.object(webhook.frappe.db, "rollback") as rollback,
			patch.object(webhook.frappe.db, "set_value") as write,
			patch.object(webhook.frappe.db, "get_value", return_value="contact"),
			patch.object(webhook.frappe, "log_error"),
			patch("onechat.inbox.conversations.publish") as publish,
		):
			webhook.receive_media({"type":"audio","audio":{"id":"media"}}, {}, MagicMock())
			insert.assert_called_once()
			rollback.assert_called_once_with(save_point="onechat_inbound_media")
			self.assertEqual(write.call_args.args[2], "error_message")
			publish.assert_called_once_with("contact", "message")
