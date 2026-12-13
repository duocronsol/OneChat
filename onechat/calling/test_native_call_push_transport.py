"""Transport expiry and refresh tests; no real secrets or provider calls."""

import sys
import time
import types
import unittest
from unittest.mock import MagicMock, patch

from onechat.calling import native_call_push_transport as transport


class NativePushTransportTests(unittest.TestCase):
	def setUp(self):
		self.now = int(time.time())
		self.target = {
			"push_token": "token:" + "b" * 48,
			"expires": self.now + 20,
			"token_digest": "t",
			"enrollment_digest": "e",
			"enrollment_modified": "m",
			"payload": {
				"onechat_transport": "native-call-v1",
				"origin": "https://qa.onechat.example",
				"offer": "a" * 64,
				"binding": "c" * 64,
				"expires": str(self.now + 20),
			},
		}
		self.factory = MagicMock()
		self.http = self.factory.return_value.__enter__.return_value
		self.reply = self.http.stream.return_value.__enter__.return_value
		self.reply.status_code = 200
		self.httpx = types.SimpleNamespace(Client=self.factory, Timeout=MagicMock())
		self.addCleanup(patch.stopall)
		patch.dict(sys.modules, {"httpx": self.httpx}).start()
		patch.dict("os.environ", {"ONECHAT_NATIVE_FCM_PROJECT": "onechat-qa"}).start()
		patch.object(transport, "_firebase_bearer", return_value="fake-test-only").start()

	def test_one_attempt_to_fixed_fcm_endpoint(self):
		self.assertEqual(transport.send("fcm", self.target, refresh=lambda: self.target), "accepted")
		self.http.stream.assert_called_once()
		verb, target = self.http.stream.call_args.args
		self.assertEqual(verb, "POST")
		self.assertEqual(target, "https://fcm.googleapis.com/v1/projects/onechat-qa/messages:send")
		self.assertFalse(self.factory.call_args.kwargs["trust_env"])
		self.assertFalse(self.factory.call_args.kwargs["follow_redirects"])

	def test_rejects_revoked_and_rotated_enrollment_after_auth(self):
		for changed in (None, {**self.target, "enrollment_modified": "new"}):
			self.assertEqual(transport.send("fcm", self.target, refresh=lambda: changed), "skipped")
		self.http.stream.assert_not_called()

	def test_inconsistent_provider_error_is_not_retryable(self):
		self.reply.status_code = 503
		self.reply.iter_bytes.return_value = [b"{}"]
		self.assertEqual(transport.send("fcm", self.target, refresh=lambda: self.target), "unknown")
		self.http.stream.assert_called_once()
