"""Single-leg native transfer checks; never dials or affects an actual call."""

from unittest import TestCase
from unittest.mock import MagicMock, patch

import frappe

from onechat.calling import agent, native_devices

OFFER = "a" * 64


class TestNativeBackgroundTransfer(TestCase):
	def setUp(self):
		self.addCleanup(patch.stopall)
		self.doc = frappe._dict(
			name=OFFER, agent="agent-a", status="Held", account="sandbox", agent_device_digest="binding",
			transfer_count=0, save=MagicMock(),
		)
		patch.dict(frappe.conf, {"onechat_native_background_transfer_pilot": True}).start()
		self.owned = patch.object(native_devices, "owned_media", return_value=self.doc).start()
		patch.object(native_devices.ledger, "account_enabled", return_value=True).start()
		self.allowed = patch.object(agent, "individual_transfer_allowed", return_value=True).start()
		self.signal = patch.object(agent, "control").start()
		self.deadline = patch.object(agent.reservations, "set_deadline").start()
		self.notice = patch("onechat.calling.notify.incoming").start()
		self.rollback = patch.object(frappe.db, "rollback").start()

	def result(self, target):
		return native_devices.native_media_transfer(OFFER, target).get_json()

	def test_reassign_only_after_call_stays_open_and_agent_detaches(self):
		self.signal.side_effect = [{"ok": True}, {"caller": "connected", "agent": "absent", "outbound": False}]
		self.assertEqual(self.result("agent-b"), {"ok": True, "status": "Queued"})
		self.assertIsNone(self.doc.agent)
		self.assertIsNone(self.doc.agent_device_digest)
		self.assertEqual(self.doc.queue_user, "agent-b")
		self.assertEqual(self.doc.last_transfer_agent, "agent-a")
		self.doc.save.assert_called_once_with(ignore_permissions=True)
		self.notice.assert_called_once_with(self.doc)

	def test_signal_ack_alone_does_not_transfer(self):
		self.signal.side_effect = [{"ok": True}, {"caller": "connected", "agent": "connected", "outbound": False}]
		self.assertEqual(self.result("agent-b"), {"ok": False, "ambiguous": True})
		self.assertEqual(self.doc.agent, "agent-a")
		self.doc.save.assert_not_called()
		self.notice.assert_not_called()
		self.rollback.assert_called_once()

	def test_refuses_wrong_device_and_disallowed_destination(self):
		self.owned.return_value = None
		self.assertEqual(self.result("agent-b"), {"ok": False})
		self.owned.return_value = self.doc
		self.allowed.return_value = False
		self.assertEqual(self.result("unavailable"), {"ok": False})
		self.signal.assert_not_called()
		self.doc.save.assert_not_called()

	def test_default_off_before_touching_call_and_no_attended_race(self):
		frappe.conf["onechat_native_background_transfer_pilot"] = False
		self.assertEqual(self.result("agent-b"), {"ok": False})
		self.owned.assert_not_called()
		frappe.conf["onechat_native_background_transfer_pilot"] = True
		self.doc.attended_phase = "offered"
		self.assertEqual(self.result("agent-b"), {"ok": False})
		self.signal.assert_not_called()
