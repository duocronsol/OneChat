import unittest

from onechat.calling.signaling import SignalError, authenticate, normalize, signature


class TestCallSignaling(unittest.TestCase):
	def test_call_only(self):
		self.assertEqual(normalize({"field": "messages"}, "123"), [])

	def test_account_scope(self):
		with self.assertRaises(SignalError):
			normalize({"field": "calls", "value": {"metadata": {"phone_number_id": "456"}}}, "123")

	def test_normalize_sdp_not_in_repr(self):
		change = {"field": "calls", "value": {"metadata": {"phone_number_id": "123"}, "calls": [
			{"id": "wacid.a", "from": "15550001234", "timestamp": "100", "event": "connect",
			 "session": {"sdp_type": "offer", "sdp": "private-sdp"}}
		]}}
		event = normalize(change, "123")[0]
		self.assertEqual(event.sdp_type, "offer")
		self.assertNotIn("private-sdp", repr(event))
		self.assertEqual(event.event_key(), normalize(change, "123")[0].event_key())

	def test_signed_envelope_replay_and_tamper(self):
		secret, body, timestamp, nonce = b"a" * 32, b"{}", 100, "abc"
		sig = signature(secret, body, timestamp, nonce)
		seen = set()
		def claim(value):
			if value in seen:
				return False
			seen.add(value)
			return True
		self.assertTrue(authenticate(secret, body, timestamp, nonce, sig, claim, now=100))
		with self.assertRaises(SignalError):
			authenticate(secret, body, timestamp, nonce, sig, claim, now=100)
		with self.assertRaises(SignalError):
			authenticate(secret, b"tampered", timestamp, nonce, sig, claim, now=100)
		with self.assertRaises(SignalError):
			authenticate(secret, body, timestamp, nonce, sig, claim, now=200)
