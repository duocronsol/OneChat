import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock,patch
from onechat.calling import outbound_history as h,permission_request as p,capacity, outbound_attempts as o
from onechat.calling.outbound_events import parse
from onechat.calling import inbox_activity as a, reviews
import onechat.workspace as workspace
import frappe

def row(**kw):
    return SimpleNamespace(**dict(dict(name="a"*32,agent="agent",contact="contact",account="account",status="Connected",creation="2026-12-06",connected_at=None,ended_at=None,provider_id="wacid.fixture",provider_accepted=1,failure_stage=None),**kw))

class TestOutboundRelease(unittest.TestCase):
    def test_history_public_projection(self):
        data=h.project(row(device_digest="secret",phone_id="123",destination="private",failure_stage="secret"))
        self.assertEqual(data["direction"],"Outbound")
        self.assertEqual(data["kind"],"call")
        self.assertFalse(data["unreviewed"])
        for key in ("device_digest","phone_id","destination","provider_id"):
            self.assertNotIn(key,data)
        self.assertIsNone(data["failure_stage"])

    def test_history_excludes_preflight_cancel(self):
        self.assertFalse(h.placed(row(status="Completed",provider_id=None,failure_stage="cancelled_before_dial")))
        self.assertTrue(h.placed(row(status="Expired",provider_id=None,failure_stage="provider_unknown")))

    def test_active_history_own_agent_and_contact_acl(self):
        with patch.object(h.accounts,"can_use",return_value=True),patch.object(h.visibility,"can_see",return_value=True),patch.object(h,"can_read",return_value=True):
            self.assertTrue(h.visible(row(),"agent"))
            self.assertFalse(h.visible(row(),"other"))
            self.assertTrue(h.visible(row(status="Completed"),"other"))
        with patch.object(h.accounts,"can_use",return_value=False):
            self.assertFalse(h.visible(row(status="Completed"),"agent"))

    def test_timeline_mixes_directions_and_prioritizes_active(self):
        from onechat.tests.test_inbox_call_activity import row as inbound
        prefs=SimpleNamespace(hidden=lambda:[],hidden_teams=lambda:[])
        outgoing=h.project(row(status="Held"))
        with patch.object(reviews,"pending_rows",return_value=[]),patch.object(workspace,"numbers",prefs,create=True),patch.object(a,"guard"),patch.object(a.visibility,"check"),patch.object(a.frappe.db,"table_exists",return_value=True),patch.object(a.frappe,"get_all",side_effect=[[inbound(contact="contact")],[]]),patch.object(a,"visible",return_value=True),patch.object(h,"rows",return_value=[outgoing]):
            result=a.timeline("contact")
            self.assertEqual({r["direction"] for r in result["rows"]},{"Inbound","Outbound"})

    def test_permission_request_payload_and_bounds(self):
        self.assertEqual(p.payload(" Call you? "),{"type":"call_permission_request","action":{"name":"call_permission_request"},"body":{"text":"Call you?"}})
        for invalid in (" ","a"*1025,None,"a\x00b"):
            with self.assertRaises(ValueError):p.payload(invalid)

    def test_confirmation_and_provider_eligibility_required(self):
        from onechat.calling import outbound_preflight as preflight
        with patch.object(p,"scope") as scope:
            with self.assertRaises(frappe.PermissionError):p.send("contact","Call you?","NO")
            scope.assert_not_called()
        with patch.object(p,"scope",return_value=(SimpleNamespace(name="account",phone_id="123"),"15550001234")),patch.object(preflight,"check",return_value={"can_request":True,"can_call":True}),patch.object(frappe,"cache") as cache:
            with self.assertRaises(frappe.PermissionError):p.send("contact","Call you?","SEND")
            cache.assert_not_called()

    def test_permission_request_cooldown_across_agents(self):
        from onechat.calling import outbound_preflight as preflight
        account=SimpleNamespace(name="account",phone_id="123")
        with patch.object(p,"scope",return_value=(account,"15550001234")),patch.object(preflight,"check",return_value={"can_request":True,"can_call":False}),patch.object(frappe,"cache") as cache,patch.object(frappe,"get_doc") as get:
            cache.return_value.set.return_value=False
            self.assertEqual(p.send("contact","Call you?","SEND"),{"status":"cooldown"})
            get.assert_not_called()
            self.assertEqual(cache.return_value.set.call_args.kwargs,{"ex":86400,"nx":True})

    def test_permission_reply_shapes_never_grant_authority(self):
        def message(**kw):return {"interactive":{"type":"call_permission_reply","call_permission_reply":kw}}
        self.assertTrue(p.is_reply(message()))
        self.assertEqual(p.reply_summary(message(response="reject",response_source="automatic")),"rejected")
        self.assertEqual(p.reply_summary(message(response="accept",response_source="user_action",is_permanent=True)),"permanent")
        self.assertEqual(p.reply_summary(message(response="accept",response_source="automatic",is_permanent=False,expiration_timestamp="123")),"temporary")
        self.assertIsNone(p.reply_summary(message(response="accept",response_source="user_action",is_permanent="true")))
        self.assertIsNone(p.reply_summary(message(response="accept",response_source="user_action",is_permanent=False)))

    def test_capacity_validated_and_no_secrets(self):
        self.assertEqual(capacity.safe_capacity({"used":2,"limit":16,"outbound":True,"secret":"x"}),{"available":True,"used":2,"limit":16,"remaining":14,"outbound_supported":True})
        for value in ({},{"used":3,"limit":2},{"used":True,"limit":16},{"used":1,"limit":500},None):
            self.assertEqual(capacity.safe_capacity(value),{"available":False})

    def test_callback_status_correlation_and_malformed_batch(self):
        events=parse({"calls":42,"statuses":[{"type":"call","status":[]},{"type":"call","id":"wacid.abc","status":"ACCEPTED","recipient_id":"15550001234","biz_opaque_callback_data":"a"*32}]})
        self.assertEqual(len(events),1)
        self.assertEqual(events[0].correlation,"a"*32)

    def test_hold_requires_device_owner(self):
        with patch.object(o,"owned",side_effect=PermissionError),patch.object(o,"media") as media:
            with self.assertRaises(PermissionError):o.command("a"*32,"invalid","hold")
            media.assert_not_called()

    def test_confirmed_hold_does_not_unmute_in_poll(self):
        doc=MagicMock(status="Connected")
        doc.provider_accepted=1;doc.answer_applied=1
        held={"agent":"connected","caller":"connected","outbound_answered":True,"held":True}
        with patch.object(o,"owned",return_value=doc),patch.object(o,"expired",return_value=False),patch.object(o,"check_scope"),patch.object(o,"deadline"),patch.object(o,"save"),patch.object(o,"reconcile_pending"),patch.object(o,"public",side_effect=lambda d,media_ready=False:{"status":d.status,"media_ready":media_ready}),patch.object(o,"media",return_value=held) as media:
            self.assertEqual(o.command("a"*32,"token","hold"),{"status":"Held","media_ready":False})
            self.assertEqual(o.status("a"*32,"token"),{"status":"Held","media_ready":False})
            self.assertTrue(all(c.args[1]=="status" for c in media.call_args_list))
