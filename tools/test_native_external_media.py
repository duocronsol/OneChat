"""Synthetic endpoint tests: no Frappe DB or provider requests."""
import base64
import importlib.util
import json
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

from onechat.inbox import native_external_media_policy as policy
from onechat.collaboration import media_policy

SOURCE = Path(__file__).resolve().parents[1] / "onechat/inbox/native_external_media.py"
NONCE = "12345678-1234-1234-1234-123456789abc"
CONTENT = b"%PDF-1.4\n%%EOF"
ENCODED = base64.b64encode(CONTENT).decode()


class NativeExternalMediaEndpointTest(unittest.TestCase):
    def setUp(self):
        self.frappe = MagicMock()
        self.frappe.whitelist.return_value = lambda fn: fn
        self.frappe._ = lambda text: text
        self.frappe.PermissionError = PermissionError
        self.frappe.throw.side_effect = lambda message, *err: (_ for _ in ()).throw(
            err[0](message) if err else ValueError(message))
        self.frappe.conf = {"onechat_native_external_media": True}
        self.frappe.local = NS(site="test.example")
        self.frappe.session = NS(user="agent")
        self.frappe.as_json.side_effect = json.dumps
        self.frappe.db.get_value.return_value = "WhatsApp"
        self.frappe.cache().make_key.side_effect = lambda k: "test.example|" + k
        self.frappe.cache().set.return_value = True
        self.accounts = MagicMock()
        self.accounts.pick.return_value = "allowed"
        self.accounts.blocked.return_value = set()
        self.contact_accounts = MagicMock()
        self.conversations = MagicMock()
        self.numbers = NS(hidden=MagicMock(return_value=[]))
        self.require = MagicMock()
        self.require_app_user = MagicMock()
        self.save = MagicMock(return_value=NS(file_url="/private/files/test.pdf", is_private=1))
        self.file = MagicMock(file_name="test.pdf", file_size=len(CONTENT))
        self.file.get_content.return_value = CONTENT
        self.frappe.get_doc.return_value = self.file
        self.frappe.get_list.return_value = [NS(name="message", whatsapp_account="allowed",
            attach="/private/files/test.pdf", message_id="meta-message")]
        self.frappe.get_all.return_value = [NS(name="file", attached_to_doctype="OneChat Message", attached_to_name="message")]
        fake = {
            "frappe": self.frappe,
            "frappe.utils.file_manager": NS(save_file=self.save),
            "onechat.collaboration": NS(media_policy=media_policy),
            "onechat.inbox": NS(accounts=self.accounts, contact_accounts=self.contact_accounts,
                conversations=self.conversations, native_external_media_policy=policy),
            "onechat.workspace": NS(numbers=self.numbers),
            "onechat.workspace.session": NS(can_read=lambda *args: True, require=self.require,
                require_app_user=self.require_app_user),
        }
        spec = importlib.util.spec_from_file_location("native_external_media_under_test", SOURCE)
        self.mod = importlib.util.module_from_spec(spec)
        with patch.dict("sys.modules", fake):
            spec.loader.exec_module(self.mod)

    def send(self, **kwargs):
        return self.mod.send("contact", "test.pdf", ENCODED, NONCE, **kwargs)

    def test_default_off_and_contact_denial_never_write(self):
        self.frappe.conf.clear()
        self.assertFalse(self.mod.capability()["enabled"])
        with self.assertRaises(PermissionError):
            self.send()
        self.frappe.conf["onechat_native_external_media"] = True
        self.conversations.check_visible.side_effect = PermissionError("Denied")
        with self.assertRaises(PermissionError):
            self.send()
        self.save.assert_not_called()
        self.conversations.send.assert_not_called()

    def test_send_is_private_and_account_window_checked(self):
        self.send(caption="quote", reply_to="message")
        self.require.assert_called_once_with("OneChat Message", "create")
        self.conversations.check_visible.assert_called_once_with("contact")
        self.contact_accounts.require_window.assert_called_once_with("contact", "allowed")
        self.save.assert_called_once_with("test.pdf", CONTENT, "OneChat Contact", "contact", is_private=1)
        self.conversations.send.assert_called_once_with(contact="contact", message="quote",
            attach="/private/files/test.pdf", content_type="document", reply_to="message", account="allowed")
        self.assertTrue(self.frappe.cache().set.call_args.kwargs["nx"])

    def test_duplicate_hidden_account_and_wrong_quote_stop_before_file(self):
        self.frappe.cache().set.return_value = False
        with self.assertRaises(ValueError):
            self.send()
        self.frappe.cache().set.return_value = True
        self.numbers.hidden.return_value = ["allowed"]
        with self.assertRaises(PermissionError):
            self.send()
        self.numbers.hidden.return_value = []
        self.frappe.get_list.return_value[0].whatsapp_account = "other"
        with self.assertRaises(ValueError):
            self.send(reply_to="message")
        self.save.assert_not_called()
        self.conversations.send.assert_not_called()

    def test_fetch_is_scoped_and_requires_file_read_permission(self):
        result = self.mod.fetch("contact", "message", max_bytes=262144)
        self.assertEqual(result["payload"], ENCODED)
        self.assertNotIn("file_url", result)
        self.assertEqual(self.frappe.get_list.call_args.kwargs["filters"],
            {"name": "message", "whatsapp_contact": "contact"})
        self.file.check_permission.assert_called_once_with("read")

    def test_no_cross_contact_file_or_remote_url_fetch(self):
        self.frappe.get_all.return_value[0].attached_to_name = "different"
        with self.assertRaises(ValueError):
            self.mod.fetch("contact", "message")
        self.frappe.get_list.return_value[0].attach = "https://example.com/a.pdf"
        with self.assertRaises(ValueError):
            self.mod.fetch("contact", "message")
        self.file.get_content.assert_not_called()

    def test_oversized_metadata_and_account_denial_block_content(self):
        self.file.file_size = 262145
        with self.assertRaises(ValueError):
            self.mod.fetch("contact", "message", 262144)
        self.numbers.hidden.return_value = ["allowed"]
        with self.assertRaises(PermissionError):
            self.mod.fetch("contact", "message")
        self.file.get_content.assert_not_called()


if __name__ == "__main__":
    unittest.main()
