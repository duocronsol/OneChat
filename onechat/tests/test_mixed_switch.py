"""Cross-direction admission and resume boundaries; no provider network."""
from datetime import datetime
from unittest import TestCase
from unittest.mock import patch
from onechat.calling import mixed_switch as m, inbound_switch as s, outbound_attempts as o, agent, ledger, reservations as r
from onechat.calling.internal_signal_policy import claim_digest
from onechat.tests.test_b07 import row, USER

TOKEN="a"*64
KEY="b"*32
NOW=datetime(2026,12,7,8)
def outgoing(**kw):
    return row(**dict(dict(name=KEY,agent=USER,status="Held",phone_id="123",contact="out",device_digest=claim_digest(TOKEN),
        provider_accepted=1,answer_applied=1,media_closed=0),**kw))
def incoming(**kw):
    return row(**dict(dict(name="inbound",agent=USER,status="Held",phone_id="123",contact="in",agent_device_digest=claim_digest(TOKEN)),**kw))

class TestMixedSwitch(TestCase):
    def setUp(self):
        for p in (patch.object(m.frappe,"throw",side_effect=PermissionError),patch.object(m,"enabled",return_value=True),
            patch.object(m,"now_datetime",return_value=NOW),patch.object(o,"expired",return_value=False),patch.object(o,"check_scope")):
            p.start();self.addCleanup(p.stop)

    def test_outbound_requires_exact_device_and_actual_held_media(self):
        state={"outbound":True,"outbound_answered":True,"held":True,"agent":"connected","caller":"connected"}
        with patch.object(o,"media",return_value=state):
            m.verify_outbound(outgoing(),USER,TOKEN,admitting=True)
            for doc,token in ((outgoing(status="Connected"),TOKEN),(outgoing(agent="other"),TOKEN),(outgoing(media_closed=1),TOKEN),
                              (outgoing(answer_applied=0),TOKEN),(outgoing(provider_accepted=0),TOKEN),(outgoing(),"c"*64)):
                with self.assertRaises(PermissionError):m.verify_outbound(doc,USER,token,admitting=True)
        for change in ({"held":False},{"outbound":False},{"outbound_answered":False},{"caller":"connecting"},{"agent":"absent"}):
            with patch.object(o,"media",return_value={**state,**change}):
                with self.assertRaises(PermissionError):m.verify_outbound(outgoing(),USER,TOKEN,admitting=True)

    def test_expired_or_disabled_pilot_cannot_admit(self):
        with patch.object(o,"expired",return_value=True):
            with self.assertRaises(PermissionError):m.verify_outbound(outgoing(),USER,TOKEN,admitting=True)
        with patch.object(m,"enabled",return_value=False):
            with self.assertRaises(PermissionError):m.verify_outbound(outgoing(),USER,TOKEN,admitting=True)

    def test_second_requires_exact_cardinality_and_user_lock(self):
        doc=outgoing()
        with patch.object(r,"lock_user") as user,patch.object(s,"active",return_value=[]),patch.object(m,"outbound_names",return_value=[KEY]),patch.object(s,"other_conflict",return_value=False) as conflict,patch.object(o,"lock",return_value=doc),patch.object(m,"verify_outbound") as verify:
            self.assertIs(m.second(USER,"inbound",KEY,TOKEN),doc)
            user.assert_called_once_with(USER)
            conflict.assert_called_once_with(USER,"inbound",NOW,exclude_outbound=KEY)
            verify.assert_called_once_with(doc,USER,TOKEN,admitting=True)
        for active,out in (([("inbound",)],[KEY]),([],[]),([],[KEY,"other"])):
            with patch.object(r,"lock_user"),patch.object(s,"active",return_value=active),patch.object(m,"outbound_names",return_value=out),patch.object(o,"lock") as lock:
                with self.assertRaises(PermissionError):m.second(USER,"inbound",KEY,TOKEN)
                lock.assert_not_called()

    def test_candidate_rejects_cross_account_phone_same_contact_and_nonpersonal(self):
        valid=incoming(queue_user=USER)
        m.candidate(outgoing(),valid,USER)
        for changes in ({"account":"other"},{"phone_id":"456"},{"contact":"out"},{"queue_user":None},{"queue_user":"other"}):
            with self.assertRaises(PermissionError):m.candidate(outgoing(),incoming(queue_user=USER,**changes) if "queue_user" not in changes else incoming(**changes),USER)

    def test_resume_inbound_only_exempts_exact_held_outbound(self):
        doc=incoming();other=outgoing()
        with patch.object(m,"outbound_names",return_value=[KEY]),patch.object(s,"other_conflict",return_value=False),patch.object(o,"lock",return_value=other),patch.object(m,"verify_outbound") as verify:
            m.resume_inbound(doc,USER,TOKEN)
            verify.assert_called_once_with(other,USER,TOKEN)
            other.phone_id="other"
            with self.assertRaises(PermissionError):m.resume_inbound(doc,USER,TOKEN)

    def test_resume_outbound_blocks_pending_lease_and_third_leg(self):
        for incoming_names,conflict in (([],True),([("a",),("b",)],False)):
            with patch.object(m,"outbound_names",return_value=[KEY]),patch.object(s,"other_conflict",return_value=conflict),patch.object(s,"active",return_value=incoming_names),patch.object(ledger,"lock") as lock:
                with self.assertRaises(PermissionError):m.resume_outbound(outgoing(),USER,TOKEN)
                lock.assert_not_called()

    def test_resume_outbound_needs_exact_held_inbound_proof(self):
        doc=outgoing();other=incoming()
        with patch.object(m,"outbound_names",return_value=[KEY]),patch.object(s,"other_conflict",return_value=False),patch.object(s,"active",return_value=[("inbound",)]),patch.object(ledger,"lock",return_value=other),patch.object(s,"verify_held") as verify:
            m.resume_outbound(doc,USER,TOKEN)
            verify.assert_called_once_with(other,USER,TOKEN,NOW,admitting=False)
            verify.side_effect=PermissionError
            with self.assertRaises(PermissionError):m.resume_outbound(doc,USER,TOKEN)
