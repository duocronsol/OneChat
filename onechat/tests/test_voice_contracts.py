import hashlib
import hmac
from unittest import TestCase

from onechat.calling.meta import action_payload, verify_account_signature
from onechat.calling.signaling import SignalError
from onechat.calling.state import Candidate, queue_order, transition


class TestVoiceContracts(TestCase):
	def test_signature_is_account_specific(self):
		body = b'{"entry":[]}'
		sig = "sha256=" + hmac.new(b"account-one", body, hashlib.sha256).hexdigest()
		self.assertTrue(verify_account_signature("account-one", body, sig))
		self.assertFalse(verify_account_signature("account-two", body, sig))
		self.assertFalse(verify_account_signature("account-one", body + b" ", sig))

	def test_accept_payload(self):
		payload = action_payload("wacid.example", "accept", "v=0\r\n")
		self.assertEqual(payload["session"]["sdp_type"], "answer")
		self.assertNotIn("session", action_payload("wacid.example", "terminate"))

	def test_outbound_and_missing_sdp_rejected(self):
		for action in ("connect", "accept"):
			with self.assertRaises(SignalError):
				action_payload("wacid.example", action)

	def test_terminal_states_not_reopened(self):
		self.assertEqual(transition("Ringing", "Ended"), "Missed")
		self.assertEqual(transition("Missed", "Agent connected"), "Missed")

	def test_hold_resume_and_transfer(self):
		self.assertEqual(transition("Connected", "Hold"), "Held")
		self.assertEqual(transition("Held", "Resume"), "Connected")
		self.assertEqual(transition("Connected", "Transfer"), "Queued")

	def test_queue_capacity_and_preference(self):
		agents = [Candidate("a", True, 0, 1), Candidate("b", True, 1, 2),
		          Candidate("c", True, 1, 1), Candidate("d", False, 0, 1)]
		self.assertEqual(queue_order(agents, preferred="b"), ["b", "a"])
		self.assertEqual(queue_order(agents, preferred="c"), ["a", "b"])
