"""Native hold checks for a single enrolled leg; no live bridge."""

from unittest import TestCase
from unittest.mock import MagicMock, patch

import frappe

from onechat.calling import inbound_switch, native_devices
from onechat.calling.signaling import SignalError

CALL = "f" * 64


class TestNativeBackgroundHold(TestCase):
	def setUp(self):
		self.addCleanup(patch.stopall)
		self.doc = frappe._dict(name=CALL, account="test-account", agent="test-agent", status="Connected", save=MagicMock())
		self.config = patch.dict(frappe.conf, {"onechat_native_background_hold_pilot": True}).start()
		self.owned = patch.object(native_devices, "owned_media", return_value=self.doc).start()
		self.account = patch.object(native_devices.ledger, "account_enabled", return_value=True).start()
		self.change = patch.object(inbound_switch, "confirmed_hold").start()
		self.active = patch.object(inbound_switch, "active", return_value=[(CALL,)]).start()
		self.conflict = patch.object(inbound_switch, "other_conflict", return_value=False).start()

	def test_confirmed_hold_and_idempotent_repeat(self):
		self.assertEqual(native_devices.native_media_set_hold(CALL, True).get_json(), {"ok": True, "status": "Held"})
		self.assertEqual(native_devices.native_media_set_hold(CALL, True).get_json(), {"ok": True, "status": "Held"})
		self.assertEqual(self.change.call_count, 2)
		self.change.assert_called_with(self.doc, "hold")
		self.doc.save.assert_called_once_with(ignore_permissions=True)

	def test_resume_never_overlaps_another_native_or_browser_leg(self):
		self.doc.status = "Held"
		self.active.return_value = [(CALL,), ("other",)]
		self.assertEqual(native_devices.native_media_set_hold(CALL, False).get_json(), {"ok": False})
		self.active.return_value = [(CALL,)]
		self.conflict.return_value = True
		self.assertEqual(native_devices.native_media_set_hold(CALL, False).get_json(), {"ok": False})
		self.change.assert_not_called()

	def test_resume_requires_media_confirmation(self):
		self.doc.status = "Held"
		self.change.side_effect = SignalError("synthetic")
		self.assertEqual(native_devices.native_media_set_hold(CALL, False).get_json(), {"ok": False})
		self.assertEqual(self.doc.status, "Held")
		self.doc.save.assert_not_called()
		self.change.side_effect = None
		self.assertEqual(native_devices.native_media_set_hold(CALL, False).get_json(), {"ok": True, "status": "Connected"})

	def test_requires_pilot_exact_enrollment_and_no_transfer_in_progress(self):
		frappe.conf["onechat_native_background_hold_pilot"] = False
		self.assertEqual(native_devices.native_media_set_hold(CALL, True).get_json(), {"ok": False})
		self.owned.assert_not_called()
		frappe.conf["onechat_native_background_hold_pilot"] = True
		self.owned.return_value = None
		self.assertEqual(native_devices.native_media_set_hold(CALL, True).get_json(), {"ok": False})
		self.owned.return_value = self.doc
		self.doc.attended_phase = "offered"
		self.assertEqual(native_devices.native_media_set_hold(CALL, True).get_json(), {"ok": False})
		self.change.assert_not_called()
