"""Reverse direction qualification, including asynchronous pre-dispatch fencing."""
from datetime import datetime
from unittest import TestCase
from unittest.mock import patch
from onechat.calling import mixed_switch as m,inbound_switch as s,outbound_attempts as o,ledger
from onechat.calling.internal_signal_policy import claim_digest
from onechat.tests.test_b07 import row,USER
TOKEN="a"*64
DIGEST=claim_digest(TOKEN)
KEY="b"*32
NOW=datetime(2026,12,7,8)
SOURCE="inbound"
def original(**kw):
    return row(**dict(dict(name=SOURCE,agent=USER,account="account",phone_id="123",contact="original",status="Held",agent_device_digest=DIGEST,provider_accepted=1,agent_seen_at=NOW),**kw))
def candidate(**kw):
    return row(**dict(dict(name=KEY,agent=USER,account="account",phone_id="123",contact="other",device_digest=DIGEST,held_inbound=SOURCE),**kw))

class TestReverseMixed(TestCase):
    def setUp(self):
        for p in (patch.object(m.frappe,"throw",side_effect=PermissionError),patch.object(m,"reverse_ready",return_value=True),
            patch.object(m,"enabled",return_value=True),patch.object(m,"now_datetime",return_value=NOW)):
            p.start();self.addCleanup(p.stop)
    def verify(self,**kw):
        return m.verify_reverse(USER,SOURCE,"account","123","other",DIGEST,**kw)
    def test_reserve_proves_exact_held_source_without_raw_token(self):
        doc=original()
        with patch.object(s,"active",return_value=[(SOURCE,)]),patch.object(m,"outbound_names",return_value=[]),patch.object(s,"other_conflict",return_value=False),patch.object(ledger,"lock",return_value=doc),patch.object(s,"verify_held_digest") as proof:
            self.assertIs(self.verify(),doc)
            proof.assert_called_once_with(doc,USER,DIGEST,NOW,admitting=False)
    def test_only_one_source_and_one_candidate(self):
        for incoming,out in (([],[]),([("another",)],[]),([(SOURCE,),("third",)],[]),([(SOURCE,)],[KEY])):
            with patch.object(s,"active",return_value=incoming),patch.object(m,"outbound_names",return_value=out),patch.object(ledger,"lock") as lock:
                with self.assertRaises(PermissionError):self.verify()
                lock.assert_not_called()
    def test_candidate_rechecks_exact_scope_at_worker_boundary(self):
        for changes in ({"account":"other"},{"phone_id":"456"},{"contact":"other"}):
            with patch.object(s,"active",return_value=[(SOURCE,)]),patch.object(m,"outbound_names",return_value=[KEY]),patch.object(s,"other_conflict",return_value=False),patch.object(ledger,"lock",return_value=original(**changes)):
                with self.assertRaises(PermissionError):m.recheck_reverse(candidate())
    def test_active_lease_or_internal_call_denies_admission(self):
        with patch.object(s,"active",return_value=[(SOURCE,)]),patch.object(m,"outbound_names",return_value=[KEY]),patch.object(s,"other_conflict",return_value=True),patch.object(ledger,"lock") as lock:
            with self.assertRaises(PermissionError):self.verify(attempt=KEY)
            lock.assert_not_called()
    def test_ended_source_before_dispatch_is_not_authority(self):
        with patch.object(s,"active",return_value=[]),patch.object(m,"outbound_names",return_value=[KEY]),patch.object(s,"other_conflict",return_value=False),patch.object(ledger,"lock",return_value=original(status="Completed")):
            with self.assertRaises(PermissionError):self.verify(attempt=KEY)
            self.assertEqual(self.verify(attempt=KEY,admitting=False,allow_ended=True).status,"Completed")
    def test_ended_source_exact_device_and_no_replacement(self):
        for changes in ({"agent":"another"},{"agent_device_digest":"b"*64},{"status":"Queued"}):
            with patch.object(s,"active",return_value=[]),patch.object(m,"outbound_names",return_value=[KEY]),patch.object(s,"other_conflict",return_value=False),patch.object(ledger,"lock",return_value=original(**dict({"status":"Completed"},**changes))):
                with self.assertRaises(PermissionError):self.verify(attempt=KEY,admitting=False,allow_ended=True)
        with patch.object(s,"active",return_value=[("replacement",)]):
            with self.assertRaises(PermissionError):self.verify(attempt=KEY,admitting=False,allow_ended=True)
    def test_disabled_pilot_blocks_new_dispatch_but_not_existing_pair(self):
        with patch.object(m,"enabled",return_value=False),patch.object(s,"active",return_value=[(SOURCE,)]),patch.object(m,"outbound_names",return_value=[KEY]),patch.object(s,"other_conflict",return_value=False),patch.object(ledger,"lock",return_value=original()),patch.object(s,"verify_held_digest"):
            with self.assertRaises(PermissionError):self.verify(attempt=KEY)
            self.assertIsNotNone(self.verify(attempt=KEY,admitting=False))
    def test_missing_schema_and_invalid_source_fail_closed(self):
        with patch.object(m,"reverse_ready",return_value=False):
            with self.assertRaises(PermissionError):self.verify()
        for name in ("",None,[], "a"*141):
            with self.assertRaises(PermissionError):m.verify_reverse(USER,name,"account","123","other",DIGEST)
    def test_single_call_path_does_not_recheck_source(self):
        with patch.object(m,"verify_reverse") as check:
            self.assertTrue(o.reverse_valid(candidate(held_inbound=None)))
            check.assert_not_called()
        with patch.object(m,"verify_reverse",side_effect=PermissionError):
            self.assertFalse(o.reverse_valid(candidate()))
    def test_worker_proof_does_not_expose_held_identifier(self):
        doc=candidate(status="Reserved",deadline=None,connected_at=None,failure_stage=None)
        self.assertNotIn("held_inbound",o.public(doc))
        self.assertNotIn("device_digest",o.public(doc))
