"""Offline tests for the native sender. No Frappe bench or provider needed."""

import importlib.util
import json
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

SOURCE = Path(__file__).resolve().parents[1] / "onechat/workspace/native_message_push.py"
TOKEN = "ExpoPushToken[synthetic_01234]"


class NativeMessagePushTest(unittest.TestCase):
	def setUp(self):
		self.frappe = MagicMock()
		self.frappe.whitelist.return_value = lambda fn: fn
		self.frappe.PermissionError = PermissionError
		self.frappe.throw.side_effect = lambda message, *error: (_ for _ in ()).throw(
			error[0](message) if error else ValueError(message)
		)
		self.frappe.conf = {"onechat_native_message_push": True, "onechat_expo_push_access_token": "mock"}
		self.frappe.session = NS(user="synthetic-agent", sid="test-cookie")
		self.frappe.request = NS(cookies={"sid": "test-cookie"})
		self.frappe.sessions = NS(
			hash_sid=lambda value: "hashed-" + value,
			get_expired_threshold=lambda: "cutoff",
			get_expiry_in_seconds=lambda value: int(value),
		)
		self.frappe.db.get_value.return_value = NS(sessiondata="{}")
		self.requests = MagicMock()
		self.client = self.requests.Session.return_value.__enter__.return_value
		self.client.post.return_value = NS(status_code=200, json=lambda: {"data": {"status": "ok"}})
		fake = {
			"frappe": self.frappe,
			"frappe.utils": NS(
				add_to_date=lambda now, **kwargs: now,
				now_datetime=lambda: "now",
				time_diff_in_seconds=lambda now, updated: 600,
			),
			"frappe.utils.password": NS(encrypt=lambda value: value, decrypt=lambda value: value),
			"onechat.workspace": NS(
				push_devices=NS(DOCTYPE="OneChat Push Device", MAX_DEVICES=8, guard=MagicMock())
			),
			"requests": self.requests,
		}
		spec = importlib.util.spec_from_file_location("native_message_push_under_test", SOURCE)
		self.mod = importlib.util.module_from_spec(spec)
		with patch.dict("sys.modules", fake):
			spec.loader.exec_module(self.mod)
		self.key = self.mod.device_id(TOKEN)
		self.device = NS(
			user="synthetic-agent",
			encrypted_subscription=json.dumps(
				{
					"token": TOKEN,
					"session": "hashed-test-cookie",
				}
			),
		)

	def test_payload_is_fixed_and_expires(self):
		self.assertEqual(self.mod.deliver(self.key, self.device, "internal_message", 60), "accepted")
		call = self.client.post.call_args
		self.assertEqual(call.args, ("https://exp.host/--/api/v2/push/send",))
		self.assertFalse(call.kwargs["allow_redirects"])
		self.assertEqual(
			set(call.kwargs["json"]), {"to", "title", "body", "channelId", "sound", "ttl", "data"}
		)
		self.assertEqual(call.kwargs["json"]["data"], {"version": 1, "kind": "message"})
		self.assertEqual(call.kwargs["json"]["ttl"], 60)

	def test_native_call_send_and_mismatched_device_are_blocked(self):
		self.assertEqual(self.mod.deliver(self.key, self.device, "call", 30), "not_ready")
		self.assertEqual(self.mod.deliver("different", self.device, "message", 30), "not_ready")
		self.assertEqual(self.mod.deliver(self.key, self.device, "message", 301), "not_ready")
		self.client.post.assert_not_called()

	def test_disabled_config_or_deleted_session_never_sends(self):
		self.frappe.db.get_value.return_value = None
		self.assertEqual(self.mod.deliver(self.key, self.device, "message", 60), "not_ready")
		self.frappe.db.get_value.assert_called_once_with(
			"Sessions",
			{
				"sid": "hashed-test-cookie",
				"user": "synthetic-agent",
				"status": "Active",
				"lastupdate": [">", "cutoff"],
			},
			["sessiondata", "lastupdate"],
			order_by="lastupdate desc",
			as_dict=True,
		)
		self.frappe.db.get_value.return_value = NS(sessiondata="{}")
		del self.frappe.conf["onechat_expo_push_access_token"]
		self.assertEqual(self.mod.deliver(self.key, self.device, "message", 60), "not_ready")
		self.client.post.assert_not_called()

	def test_impersonated_or_expired_session_never_sends(self):
		for data in (
			{"impersonated_by": "other"},
			{"session_end": "2025-02-01T00:00:00+00:00"},
			["malformed"],
		):
			self.frappe.db.get_value.return_value = NS(sessiondata=json.dumps(data))
			self.assertEqual(self.mod.deliver(self.key, self.device, "message", 60), "not_ready")
		self.client.post.assert_not_called()

	def test_enrollment_requires_matching_cookie_and_never_takes_another_agents_row(self):
		self.frappe.request.cookies.clear()
		with self.assertRaises(PermissionError):
			self.mod.enroll(TOKEN)
		self.frappe.db.set_value.assert_not_called()
		self.frappe.request.cookies["sid"] = "test-cookie"
		self.frappe.db.get_value.side_effect = [
			NS(sessiondata="{}"),
			"synthetic-agent",
			NS(user="different", transport="Expo"),
		]
		with self.assertRaises(PermissionError):
			self.mod.enroll(TOKEN)
		self.frappe.db.set_value.assert_not_called()

	def test_revoke_is_scoped_to_current_owner_and_transport(self):
		self.frappe.db.get_value.return_value = None
		self.assertEqual(self.mod.revoke(TOKEN), {"revoked": False})
		self.frappe.db.get_value.assert_called_once_with(
			"OneChat Push Device",
			{"name": self.key, "user": "synthetic-agent", "transport": "Expo"},
			"name",
			for_update=True,
		)
		self.frappe.db.delete.assert_not_called()

	def test_old_frappe_session_literals_and_custom_timeout(self):
		del self.frappe.sessions.hash_sid
		self.assertEqual(self.mod.session_id(), "test-cookie")
		self.frappe.db.get_value.return_value = NS(sessiondata="{'user': 'synthetic-agent'}")
		self.assertTrue(self.mod.live_session("synthetic-agent", "test-cookie"))
		self.frappe.db.get_value.return_value = NS(sessiondata="{'session_expiry': '60'}", lastupdate="past")
		self.assertFalse(self.mod.live_session("synthetic-agent", "test-cookie"))
		self.frappe.db.get_value.return_value = NS(sessiondata="{'impersonated_by': 'admin'}")
		self.assertFalse(self.mod.live_session("synthetic-agent", "test-cookie"))

	def test_provider_invalid_token_is_terminal(self):
		self.client.post.return_value.json = lambda: {
			"data": {"status": "error", "details": {"error": "DeviceNotRegistered"}},
		}
		self.assertEqual(self.mod.deliver(self.key, self.device, "message", 60), "expired")
		self.client.post.assert_called_once()


if __name__ == "__main__":
	unittest.main()
