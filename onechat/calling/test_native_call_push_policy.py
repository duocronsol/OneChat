"""Deterministic transport policy tests; no real providers or Frappe required."""

import unittest
import uuid

from onechat.calling.native_call_push_policy import apns_request, fcm_request, receipt


class NativeCallPushPolicyTests(unittest.TestCase):
	def setUp(self):
		self.now = 1700000000
		native = {"origin": "https://qa.onechat.example", "offer": "a" * 64, "binding": "b" * 64}
		self.ios = {
			"push_token": "a1" * 16,
			"expires": self.now + 30,
			"payload": {
				"aps": {},
				"onechat": {**native, "v": 1, "uuid": str(uuid.UUID(int=15)), "expires": self.now + 30},
			},
		}
		self.android = {
			"push_token": "token:" + "c" * 40,
			"expires": self.now + 26,
			"payload": {**native, "onechat_transport": "native-call-v1", "expires": str(self.now + 26)},
		}

	def test_apns_uses_fixed_topic_http2_and_short_expiry(self):
		req = apns_request(self.ios, sandbox=True, now=self.now)
		self.assertTrue(req.http2_required)
		self.assertTrue(req.url.startswith("https://api.sandbox.push.apple.com/3/device/"))
		self.assertEqual(req.headers["apns-topic"], "com.duocron.onechat.voip")
		self.assertEqual(req.headers["apns-push-type"], "voip")
		self.assertEqual(req.headers["apns-expiration"], "0")
		self.assertNotIn(self.ios["push_token"], repr(req))

	def test_fcm_is_data_only_and_short_lived(self):
		req = fcm_request(self.android, project="qa-onechat", now=self.now)
		self.assertEqual(req.url, "https://fcm.googleapis.com/v1/projects/qa-onechat/messages:send")
		msg = req.body["message"]
		self.assertEqual(msg["android"], {"priority": "HIGH", "ttl": "26s"})
		self.assertNotIn("notification", msg)

	def test_rejects_stale_frames_wrong_tokens_and_extra_fields(self):
		self.assertIsNone(apns_request(self.ios, sandbox=True, now=self.ios["expires"]))
		self.assertIsNone(fcm_request(self.android, project="other/escape", now=self.now))
		self.android["payload"]["caller"] = "private"
		self.assertIsNone(fcm_request(self.android, project="qa-onechat", now=self.now))
		self.ios["push_token"] = "/malformed"
		self.assertIsNone(apns_request(self.ios, sandbox=False, now=self.now))

	def test_never_retires_for_generic_auth_config_or_ambiguous_failure(self):
		self.assertEqual(receipt("apns", 410, {"reason": "Unregistered"}), "retire")
		self.assertEqual(receipt("apns", 400, {"reason": "BadDeviceToken"}), "failed")
		self.assertEqual(receipt("fcm", 404, {"error": {"status": "NOT_FOUND"}}), "failed")
		fcm_error = {
			"@type": "type.googleapis.com/google.firebase.fcm.v1.FcmError",
			"errorCode": "UNREGISTERED",
		}
		self.assertEqual(receipt("fcm", 404, {"error": {"details": [fcm_error]}}), "retire")
		self.assertEqual(receipt("fcm", 429, {}), "unknown")
		self.assertEqual(receipt("apns", 503, {}), "unknown")
		self.assertEqual(receipt("fcm", 200, {}), "accepted")
