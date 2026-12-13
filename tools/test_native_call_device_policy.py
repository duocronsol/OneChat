"""No database or remote services needed for these policy checks."""

import unittest

from onechat.calling import native_device_policy as policy


class NativeCallDevicePolicyTest(unittest.TestCase):
	def test_random_rotation_changes_only_credential(self):
		device = "a" * 64
		first = policy.issue(device)
		second = policy.issue(device)
		self.assertNotEqual(first, second)
		self.assertEqual(policy.parse(first), policy.device_key(device))
		self.assertTrue(policy.matching(first, policy.digest(first)))
		self.assertFalse(policy.matching(first, policy.digest(second)))
		self.assertNotIn(first, policy.digest(first))

	def test_yield_only_fixed_format_device_key(self):
		first = policy.issue("b" * 64)
		for bad in (None, first + "x", first + "\n", "X" + first, "n" * 12000, "NCD1.{id}.bad"):
			self.assertIsNone(policy.parse(bad))
			self.assertFalse(policy.matching(bad, policy.digest(first)))
		with self.assertRaises(ValueError):
			policy.issue("short")

	def test_credential_for_another_device_cannot_match(self):
		a = policy.issue("a" * 64)
		b = policy.issue("b" * 64)
		switched_prefix = b[:70] + a[70:]
		self.assertFalse(policy.matching(switched_prefix, policy.digest(a)))
		self.assertNotEqual(policy.parse(a), policy.parse(b))


if __name__ == "__main__":
	unittest.main()
