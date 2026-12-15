"""Offline proof bounds; no live Frappe, account or calls."""

import unittest

from onechat.calling import native_offer_policy as policy


class NativeOfferPolicyTest(unittest.TestCase):
	KEY = b"unit-test-not-a-real-key" * 2
	BASE = ("site-a.example", "agent-a", "session-a", "device-a", "offer-a", "epoch-a", "redirect-a")

	def test_only_exact_scope_and_project_key(self):
		proof = policy.issue(self.KEY, self.BASE, 100)
		for index, field in enumerate(self.BASE):
			other = list(self.BASE)
			other[index] = field + "-other"
			self.assertFalse(policy.verify(self.KEY, other, 101, proof))
		self.assertFalse(policy.verify(b"wrong", self.BASE, 101, proof))
		self.assertTrue(policy.verify(self.KEY, self.BASE, 111, proof))

	def test_old_future_or_damaged_offers_fail(self):
		proof = policy.issue(self.KEY, self.BASE, 100, 5)
		self.assertTrue(policy.verify(self.KEY, self.BASE, 104, proof))
		self.assertFalse(policy.verify(self.KEY, self.BASE, 105, proof))
		self.assertFalse(policy.verify(self.KEY, self.BASE, 90, proof))
		for bad in (None, "", proof + "\n", "0" + proof, "9" * 10000, proof[:-1]):
			self.assertFalse(policy.verify(self.KEY, self.BASE, 100, bad))

	def test_caps_claim_window_and_checks_fixed_ids(self):
		proof = policy.issue(self.KEY, self.BASE, 100, 500)
		self.assertTrue(proof.startswith("112."))
		self.assertTrue(policy.valid_id("a" * 64))
		self.assertFalse(policy.valid_id("a" * 65))
		self.assertFalse(policy.valid_id("a" * 64 + "\n"))
		self.assertFalse(policy.valid_id(None))

	def test_native_answer_lease_requires_same_device(self):
		device = "a" * 64
		lease = policy.issue_lease(device)
		self.assertLessEqual(len(lease), 100)
		self.assertTrue(policy.lease_allows_device(lease, device))
		self.assertFalse(policy.lease_allows_device(lease, "b" * 64))
		self.assertFalse(policy.lease_allows_device(lease, None))
		self.assertTrue(policy.lease_allows_device("legacy-lease", None))


if __name__ == "__main__":
	unittest.main()
