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

	def test_opaque_identity_and_explicit_phone_are_separate(self):
		change = {"field":"calls","value":{"metadata":{"phone_number_id":"123"},"calls":[
			{"id":"wacid.a","from_user_id":"opaque.123456789","from":"15550001234","timestamp":"100","event":"connect"}]}}
		event = normalize(change,"123")[0]
		self.assertEqual(event.peer,"opaque.123456789")
		self.assertEqual(event.caller_number,"15550001234")
		self.assertNotIn("15550001234",repr(event))

	def test_opaque_only_never_guessed_as_phone(self):
		change = {"field":"calls","value":{"metadata":{"phone_number_id":"123"},"calls":[
			{"id":"wacid.a","from_user_id":"1234567890123456789","timestamp":"100","event":"connect"}]}}
		self.assertEqual(normalize(change,"123")[0].caller_number,"")

	def test_conflicting_numeric_identifiers_rejected(self):
		change = {"field":"calls","value":{"metadata":{"phone_number_id":"123"},"calls":[
			{"id":"wacid.a","from_user_id":"15550001234","from":"15550001235","timestamp":"100","event":"connect"}]}}
		with self.assertRaises(SignalError):
			normalize(change,"123")

	def test_terminal_status_is_allowlisted(self):
		call={"id":"wacid.a","from":"15550001234","timestamp":"100","event":"terminate","status":"FAILED"}
		change={"field":"calls","value":{"metadata":{"phone_number_id":"123"},"calls":[call]}}
		self.assertEqual(normalize(change,"123")[0].termination_status,"FAILED")
		call["status"]="private arbitrary text"
		self.assertEqual(normalize(change,"123")[0].termination_status,"")
