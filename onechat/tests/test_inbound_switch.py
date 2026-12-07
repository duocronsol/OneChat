"""Mock boundary tests for exact-device two-inbound-call admission."""
from datetime import datetime,timedelta
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch,MagicMock
from onechat.calling import inbound_switch as s, agent, ledger, reservations as r
from onechat.calling.internal_signal_policy import claim_digest
from onechat.calling.signaling import SignalError
from onechat.tests.test_b07 import row, USER
NOW=datetime(2026,12,7,8)
TOKEN="a"*64
def first(**kw):
    return row(**dict(dict(name="first",agent=USER,status="Held",provider_accepted=1,agent_device_digest=claim_digest(TOKEN),agent_seen_at=NOW,phone_id="123"),**kw))

class TestInboundSwitch(TestCase):
    def setUp(self):
        self.patches=[patch.object(s.frappe,"throw",side_effect=PermissionError),patch.object(s,"enabled",return_value=True),patch.object(ledger,"account_enabled",return_value=True),
            patch.object(s,"now_datetime",return_value=NOW),patch.object(s,"get_datetime",side_effect=lambda x:x),
            patch.object(s,"add_to_date",side_effect=lambda x,**kw:x+timedelta(**kw)),patch.object(agent,"visible",return_value=True)]
        for p in self.patches:p.start();self.addCleanup(p.stop)

    def test_bound_token_and_legacy_single_call(self):
        doc=row()
        with patch.object(s,"ready",return_value=True):
            s.bind(doc,TOKEN)
            self.assertEqual(doc.agent_device_digest,claim_digest(TOKEN))
            s.check_token(doc,TOKEN)
            for bad in (None,"b"*64,"invalid"):
                with self.assertRaises(PermissionError):s.check_token(doc,bad)
            with self.assertRaises(PermissionError):s.bind(doc,"invalid")
        with patch.object(s,"ready",return_value=False):
            doc=row();s.bind(doc,TOKEN);self.assertIsNone(doc.agent_device_digest)

    def test_held_verification_needs_fresh_exact_claim_and_media(self):
        with patch.object(s,"media_held",return_value=True):
            s.verify_held(first(),USER,TOKEN,NOW)
            for doc,token in ((first(status="Connected"),TOKEN),(first(),None),(first(agent="other"),TOKEN),
                (first(agent_seen_at=NOW-timedelta(seconds=45)),TOKEN),(first(provider_accepted=0),TOKEN)):
                with self.assertRaises(PermissionError):s.verify_held(doc,USER,token,NOW)
        with patch.object(s,"media_held",return_value=False):
            with self.assertRaises(PermissionError):s.verify_held(first(),USER,TOKEN,NOW)

    def test_media_requires_actual_two_connected_peers(self):
        for state in ({},{"held":True,"caller":"connected","agent":"connecting"},{"held":False,"caller":"connected","agent":"connected"},{"held":True,"caller":"connected","agent":"connected","outbound":True}):
            with patch.object(ledger,"control",return_value=state):self.assertFalse(s.media_held(first()))
        with patch.object(ledger,"control",return_value={"held":True,"caller":"connected","agent":"connected"}):
            self.assertTrue(s.media_held(first()))

    def test_second_exact_cardinality_and_user_lock(self):
        original=first()
        with patch.object(r,"lock_user") as user_lock,patch.object(s,"active",return_value=[("first",)]),patch.object(s,"other_conflict",return_value=False),patch.object(ledger,"lock",return_value=original),patch.object(s,"verify_held") as verify:
            self.assertIs(s.second(USER,"second","first",TOKEN),original)
            user_lock.assert_called_once_with(USER)
            verify.assert_called_once_with(original,USER,TOKEN,NOW)
        for active in ([],[("third",)],[("first",),("third",)]):
            with patch.object(r,"lock_user"),patch.object(s,"active",return_value=active),patch.object(ledger,"lock") as lock:
                with self.assertRaises(PermissionError):s.second(USER,"second","first",TOKEN)
                lock.assert_not_called()

    def test_other_transport_or_pending_lease_blocks_second(self):
        with patch.object(r,"lock_user"),patch.object(s,"active",return_value=[("first",)]),patch.object(s,"other_conflict",return_value=True),patch.object(ledger,"lock") as lock:
            with self.assertRaises(PermissionError):s.second(USER,"second","first",TOKEN)
            lock.assert_not_called()

    def test_candidate_exact_workline_personal_target_and_other_contact(self):
        valid=row(name="second",contact="other",phone_id="123",queue_user=USER)
        s.candidate(first(),valid,USER)
        for patch_values in ({"account":"wrong"},{"phone_id":"456"},{"contact":"contact"},{"queue_user":"other"},{"queue_user":None}):
            doc=valid.copy();doc.update(patch_values)
            from onechat.tests.test_b07 import Row
            with self.assertRaises(PermissionError):s.candidate(first(),Row(doc),USER)

    def test_resume_refuses_other_connected_or_expired_held_leg(self):
        current=first(name="second")
        with patch.object(s,"active",return_value=[("first",),("second",)]),patch.object(s,"other_conflict",return_value=False),patch.object(ledger,"lock",return_value=first(status="Connected")),patch.object(s,"media_held",return_value=True):
            with self.assertRaises(PermissionError):s.resume(current,USER,TOKEN)
        with patch.object(s,"active",return_value=[("first",),("second",)]),patch.object(s,"other_conflict",return_value=False),patch.object(ledger,"lock",return_value=first()),patch.object(s,"media_held",return_value=True):
            s.resume(current,USER,TOKEN)

    def test_resume_refuses_other_pending_lease(self):
        with patch.object(s,"active",return_value=[("first",)]),patch.object(s,"other_conflict",return_value=True):
            with self.assertRaises(PermissionError):s.resume(first(),USER,TOKEN)

    def test_hold_and_resume_need_actual_ack_and_status(self):
        doc=first()
        with patch.object(ledger,"control",side_effect=[{"ok":True},{"held":True}]) as media:
            s.confirmed_hold(doc,"hold")
            self.assertEqual([c.args[1] for c in media.call_args_list],["hold","status"])
        with patch.object(ledger,"control",side_effect=[{"ok":True},{"held":False,"agent":"connected","caller":"connected"}]):
            s.confirmed_hold(doc,"resume")
        with patch.object(ledger,"control",side_effect=[{"ok":True},SignalError("unknown"),{"ok":True}]) as media:
            with self.assertRaises(SignalError):s.confirmed_hold(doc,"resume")
            self.assertEqual([c.args[1] for c in media.call_args_list],["resume","status","hold"])
