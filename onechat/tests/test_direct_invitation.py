from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from onechat.calling import direct_invitation as d, invite, signaling

NOW=datetime(2026,12,7,8)
class TestDirectInvitation(TestCase):
    def test_payload_24h_and_bounds(self):
        p=invite.payload("Call me",{"button":"Call now","ttl_minutes":1440,"payload":"ocj_"+"a"*48})
        self.assertEqual(p["action"]["parameters"]["ttl_minutes"],1440)
        for ttl in (0,1441):
            with self.assertRaises(ValueError):
                invite.payload("Call me",{"ttl_minutes":ttl})
    def test_deeplink_correlation(self):
        call={"id":"c","event":"connect","from":"123456789","timestamp":"1","session":{"sdp":"v=0","sdp_type":"offer"},"deeplink_payload":"ocj_"+"b"*48}
        events=signaling.normalize({"field":"calls","value":{"metadata":{"phone_number_id":"123"},"calls":[call]}},"123")
        self.assertEqual(events[0].cta_payload,call["deeplink_payload"])
    def test_direct_target_requires_exact_claim_and_permission(self):
        doc=SimpleNamespace(name="call",account="a",contact="c",call_invitation="i")
        row=SimpleNamespace(account="a",contact="c",voice_call="call",status="Claimed",expires_at=NOW+timedelta(minutes=5),target_agent="u",target_team=None)
        with patch.object(d.tracking,"enabled_for",return_value=True),patch.object(d.invite,"enabled_for",return_value=True),patch.object(d.frappe.db,"get_value",return_value=row),patch.object(d,"now_datetime",return_value=NOW),patch("onechat.calling.direct_agent.eligible",return_value=True),patch.object(d,"recipient_allowed",return_value=True),patch("onechat.calling.reservations.capacity_conflict",return_value=None):
            self.assertEqual(d.resolve(doc),{"agent":"u"})
            row.contact="other"
            self.assertIsNone(d.resolve(doc))
            row.contact="c";row.expires_at=NOW
            self.assertIsNone(d.resolve(doc))
    def test_template_payload_uses_native_button_and_token(self):
        token="ocj_"+"c"*48
        p=d.template_payload("123456789",{"name":"call_request","language":"en"},token,30)
        button=p["template"]["components"][0]
        self.assertEqual(button["sub_type"],"voice_call")
        self.assertEqual(button["parameters"],[{"type":"ttl_minutes","ttl_minutes":30},{"type":"payload","payload":token}])
    def test_catalog_only_approved_static_utility_voice_templates(self):
        good={"name":"call","language":"en","status":"APPROVED","category":"UTILITY","components":[{"type":"BODY","text":"Please call us."},{"type":"BUTTONS","buttons":[{"type":"VOICE_CALL","text":"Call now"}]}]}
        with patch("onechat.whatsapp.accounts.graph",return_value={"data":[good,{**good,"status":"PENDING"},{**good,"category":"MARKETING"},{**good,"components":[{"type":"BODY","text":"Hi {{1}}"},good["components"][1]]}]}):
            self.assertEqual([r["value"] for r in d.approved_templates(SimpleNamespace(business_id="123"))],["call|en"])
    def test_prepare_direct_queues_agent_without_starting_ivr(self):
        from unittest.mock import MagicMock
        from onechat.calling import ledger, ivr
        doc=MagicMock()
        doc.status="Ringing";doc.prepared=0;doc.contact="C1";doc.account="a";doc.phone_id="123";doc.call_id="call"
        with patch.object(ledger,"enabled",return_value=True),patch.object(ledger,"account_enabled",return_value=True),patch.object(ledger,"lock",return_value=doc),patch.object(ledger.frappe,"get_doc",return_value=SimpleNamespace(phone_id="123")),patch.object(ledger,"control",return_value={"sdp":"v=0"}),patch("onechat.calling.meta.send") as send,patch.object(ivr,"configured_flow",return_value=None),patch("onechat.calling.invitation_route.resolve",return_value=None),patch.object(d,"resolve",return_value={"agent":"agent"}),patch.object(ledger.frappe,"enqueue") as enqueue,patch.object(ledger.frappe,"cache") as cache,patch("onechat.calling.notify.incoming") as incoming,patch("onechat.calling.conversation_episode.schedule"):
            cache.return_value.get_value.return_value="v=0"
            ledger.prepare("call")
            self.assertEqual(doc.status,"Queued")
            self.assertEqual(doc.queue_user,"agent")
            self.assertEqual(doc.queue_source,"Invitation")
            self.assertEqual(doc.prepared,1)
            self.assertEqual(doc.invitation_routed,1)
            self.assertEqual([a.args[2] for a in send.call_args_list],["pre_accept","accept"])
            self.assertEqual(enqueue.call_args.args[0],"onechat.calling.direct_invitation.wait_then_fallback")
            incoming.assert_called_once_with(doc)
    def test_fallback_never_changes_connected_call(self):
        from onechat.calling import ledger
        with patch.object(ledger,"lock",return_value=SimpleNamespace(status="Connected")),patch.object(d.frappe.db,"rollback") as rollback,patch.object(d.frappe,"enqueue") as enqueue:
            d.wait_then_fallback("call")
            rollback.assert_called_once()
            enqueue.assert_not_called()
