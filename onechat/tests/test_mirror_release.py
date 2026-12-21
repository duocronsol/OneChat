from datetime import datetime,timedelta
from unittest.mock import patch,Mock
import frappe
from onechat.tests.compat import UnitTestCase
from onechat.collaboration import mirror_release as r,mirror_worker as w,mirror_transport as t,communication_policy as p

class TestMirrorRelease(UnitTestCase):
    def test_explicit_release_and_revision_boundary(self):
        now=datetime(2026,12,21,12,2)
        cfg={"onechat_mirror_delivery_enabled":1,"onechat_mirror_approved_accounts":["A"],
             "onechat_mirror_release":{"A":{"not_before":"2026-12-21 12:00:00","policy_revision":3}}}
        with patch.object(r,"config",return_value=cfg):
            self.assertEqual(r.activation("A",3,now),datetime(2026,12,21,12))
            self.assertIsNone(r.activation("A",4,now))
            self.assertIsNone(r.activation("B",3,now))
            self.assertIsNone(r.activation("A",3,now-timedelta(minutes=3)))
            cfg["onechat_mirror_delivery_enabled"]=0
            self.assertIsNone(r.activation("A",3,now))
    def test_freshness_fail_closed(self):
        boundary=datetime(2026,12,21,12)
        self.assertFalse(r.fresh(boundary,boundary))
        self.assertFalse(r.fresh(None,boundary))
        self.assertFalse(r.fresh("garbage",boundary))
        self.assertFalse(r.fresh(boundary,None))
        self.assertTrue(r.fresh(boundary+timedelta(seconds=1),boundary))
    def test_no_policy_does_not_dispatch(self):
        with patch.object(r,"enabled",return_value=True),patch.object(r,"approved",return_value=True),patch.object(p,"read",return_value=({"mirror_requested":False,"mirror_accounts":["A"]},3)):
            self.assertIsNone(r.boundary("A"))
    def test_no_queue_until_commit_and_redis_failure_is_contained(self):
        hook=Mock()
        with patch.object(frappe.db,"after_commit",hook,create=True),patch.object(frappe,"enqueue",side_effect=RuntimeError) as send:
            w.queue("a"*64)
            send.assert_not_called()
            cb=hook.add.call_args.args[0]
            cb()
            send.assert_called_once()
    def test_known_quote_is_not_customer_traffic_after_shutdown(self):
        q={"context":{"id":"wamid.fixture"}}
        with patch.object(frappe.db,"exists",return_value=True),patch.object(r,"boundary",return_value=None):
            self.assertEqual(t.handle_text("A",q),"blocked")
        with patch.object(frappe.db,"exists",return_value=False):
            self.assertEqual(t.handle_text("A",q),"unrelated")
    def test_closed_release_no_unquoted_traffic_change(self):
        value={"metadata":{"phone_number_id":"100"},"messages":[{"id":"ordinary","text":{"body":"hi"}}]}
        with patch.object(t,"enabled",return_value=False),patch.object(frappe.db,"table_exists") as schema:
            self.assertIs(t.process_change(value,"B",b"","")[0],value)
        schema.assert_not_called()
