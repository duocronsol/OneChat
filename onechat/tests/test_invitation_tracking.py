"""Mocked database boundaries: no actual provider calls or credentials."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch
import json

from onechat.calling import invitation_tracking as t, signaling, invite, ledger
from onechat.calling.graph import GraphError
from onechat.calling.ledger import frappe

NOW=datetime(2026,12,2,12,0)
TOKEN="ocj_"+"a"*48


def event(token=TOKEN, **kw):
    d=dict(phone_id="123",call_id="call",event="connect",direction="USER_INITIATED",peer="123456789",timestamp="123",sdp="v=0",sdp_type="offer",cta_payload=token)
    d.update(kw)
    return signaling.CallEvent(**d)


def call(**kw):
    d=dict(name="call",account="account",contact="contact",peer="123456789",call_invitation="inv")
    d.update(kw)
    return SimpleNamespace(**d)


def row(**kw):
    d=dict(name="inv",status="Invited",message="message",account="account",contact="contact",
        expires_at=NOW+timedelta(seconds=30),voice_call=None,origin_flow="Flow",origin_version=2)
    d.update(kw)
    doc=SimpleNamespace(**d)
    doc.flags=SimpleNamespace()
    doc.save=MagicMock()
    return doc


class TestInvitationTracking(TestCase):
    def test_payload_random_format_and_redacted_event_repr(self):
        self.assertTrue(t.valid_payload(TOKEN))
        self.assertFalse(t.valid_payload("foo"))
        self.assertFalse(t.valid_payload("ocj_"+"z"*48))
        self.assertNotIn(TOKEN,repr(event()))
        self.assertNotEqual(t.digest(TOKEN),TOKEN)

    def test_provider_payload_is_optional_and_bounded(self):
        spec={"button":"Call now","ttl_minutes":15,"payload":TOKEN}
        self.assertEqual(invite.payload("Hi",spec)["action"]["parameters"]["payload"],TOKEN)
        spec.pop("payload")
        self.assertNotIn("payload",invite.payload("Hi",spec)["action"]["parameters"])
        with self.assertRaises(ValueError): invite.payload("Hi",{**spec,"payload":"bad"})

    def test_normalization_ignores_unrelated_or_malformed_payloads(self):
        raw={"field":"calls","value":{"metadata":{"phone_number_id":"123"},"calls":[{"id":"call","event":"connect","direction":"USER_INITIATED","from":"123456789","timestamp":"123","session":{"sdp":"v=0","sdp_type":"offer"}}]}}
        for token,expected in [(TOKEN,TOKEN),("campaign",""),("x"*513,""),(None,""),({"x":1},"")]:
            raw["value"]["calls"][0]["cta_payload"]=token
            self.assertEqual(signaling.normalize(raw,"123")[0].cta_payload,expected)

    def test_correlation_feature_is_explicitly_opt_in(self):
        with patch.object(ledger,"account_enabled",return_value=True),patch("onechat.calling.settings.feature",side_effect=lambda account,field: account=="account" and field=="voice_correlation"):
            self.assertTrue(t.enabled_for("account"))
            self.assertFalse(t.enabled_for("other"))
        with patch.object(ledger,"account_enabled",return_value=False),patch("onechat.calling.settings.feature",side_effect=lambda account,field: account=="account" and field=="voice_correlation"):
            self.assertFalse(t.enabled_for("account"))

    def test_deterministic_session_node_key(self):
        self.assertEqual(t.key("session","node"),t.key("session","node"))
        self.assertNotEqual(t.key("session","node"),t.key("other","node"))
        self.assertNotEqual(t.key("session","node"),t.key("session","other"))

    def test_begin_requires_published_session_and_unique_step(self):
        run=SimpleNamespace(session=SimpleNamespace(name="session",whatsapp_account="account"),contact="contact",flow=MagicMock())
        run.flow.get.side_effect=lambda k: {"is_active":1,"published_version":3}.get(k)
        with patch.object(t,"enabled_for",return_value=True),patch.object(frappe.db,"exists",return_value=True),patch.object(frappe,"get_doc") as get:
            with self.assertRaises(GraphError): t.begin(run,"node",15)
            get.assert_not_called()

    def test_begin_stores_digest_and_origin_without_raw_context(self):
        flow=MagicMock(); flow.name="Flow"; flow.get.side_effect=lambda k:{"is_active":1,"published_version":3}.get(k)
        run=SimpleNamespace(session=SimpleNamespace(name="session",whatsapp_account="account"),contact="contact",flow=flow)
        doc=MagicMock()
        with patch.object(t,"enabled_for",return_value=True),patch.object(frappe.db,"exists",return_value=False),patch.object(frappe,"get_doc",return_value=doc) as get,patch("frappe.utils.now_datetime",return_value=NOW),patch("frappe.utils.add_to_date",return_value=NOW+timedelta(minutes=15)):
            actual,token=t.begin(run,"node",15)
            data=get.call_args.args[0]
            self.assertIs(actual,doc)
            self.assertTrue(t.valid_payload(token))
            self.assertEqual(data["payload_digest"],t.digest(token))
            self.assertEqual((data["origin_session"],data["origin_node"],data["origin_version"]),("session","node",3))
            self.assertNotIn(token,json.dumps(data,default=str))
            doc.insert.assert_called_once_with(ignore_permissions=True)

    def test_claim_requires_exact_authenticated_connect(self):
        for ev in (event(""),event(direction="BUSINESS_INITIATED"),event(event="terminate"),event(peer="other"),event(sdp_type="answer")):
            with patch.object(t,"enabled_for",return_value=True),patch.object(frappe.db,"sql") as sql:
                self.assertIsNone(t.claim(call(),ev))
                sql.assert_not_called()

    def test_claim_revalidates_exact_contact(self):
        with patch.object(t,"enabled_for",return_value=True),patch.object(ledger,"exact_contact",return_value="other"),patch.object(frappe.db,"sql") as sql:
            self.assertIsNone(t.claim(call(),event()))
            sql.assert_not_called()

    def test_claim_matches_exact_digest_under_row_lock(self):
        invitation=row()
        with patch.object(t,"enabled_for",return_value=True),patch.object(ledger,"exact_contact",return_value="contact"),patch.object(frappe.db,"sql",return_value=[("inv",)]) as sql,patch.object(frappe,"get_doc",return_value=invitation) as get,patch("frappe.utils.get_datetime",side_effect=lambda x:x),patch("frappe.utils.now_datetime",return_value=NOW):
            self.assertEqual(t.claim(call(),event()),"inv")
            self.assertEqual(sql.call_args.args[1],(t.digest(TOKEN),))
            self.assertIn("for update",sql.call_args.args[0])
            get.assert_called_once_with(t.DOCTYPE,"inv",for_update=True)
            self.assertEqual(invitation.status,"Claimed")
            self.assertEqual(invitation.voice_call,"call")
            invitation.save.assert_called_once_with(ignore_permissions=True)

    def test_wrong_account_contact_expiry_or_unsent_invitation_never_claims(self):
        for invitation in (row(account="other"),row(contact="other"),row(expires_at=NOW),row(status="Preparing"),row(message=None),row(status="Failed")):
            with patch.object(t,"enabled_for",return_value=True),patch.object(ledger,"exact_contact",return_value="contact"),patch.object(frappe.db,"sql",return_value=[("inv",)]),patch.object(frappe,"get_doc",return_value=invitation),patch("frappe.utils.get_datetime",side_effect=lambda x:x),patch("frappe.utils.now_datetime",return_value=NOW):
                self.assertIsNone(t.claim(call(),event()))
                invitation.save.assert_not_called()

    def test_same_call_idempotent_but_different_call_rejected(self):
        invitation=row(status="Claimed",voice_call="call")
        with patch.object(t,"enabled_for",return_value=True),patch.object(ledger,"exact_contact",return_value="contact"),patch.object(frappe.db,"sql",return_value=[("inv",)]),patch.object(frappe,"get_doc",return_value=invitation):
            self.assertEqual(t.claim(call(),event()),"inv")
            self.assertIsNone(t.claim(call(name="other"),event()))
            invitation.save.assert_not_called()

    def test_duplicate_number_only_correlates_verified_manual_issue_message(self):
        from onechat.inbox import issue_store as store
        number = "123456789"
        invitation = row(issue_conversation="I", target_agent="owner", requested_by="owner", origin_flow=None)
        issue = frappe._dict(name="I", contact="contact", whatsapp_account="account",
            channel="WhatsApp", issue_access_state="Verified", status="Open", assigned_to="owner")
        actual_call = call(contact=None)
        with (patch.object(t,"enabled_for",return_value=True), patch.object(ledger,"exact_contact",return_value=None),
            patch.object(frappe.db,"sql",return_value=[("inv",)]),
            patch.object(frappe,"get_doc",return_value=invitation),
            patch.object(frappe.db,"get_value",return_value=issue),
            patch.object(frappe.db,"exists",return_value=True) as exists,
            patch("onechat.calling.issue_destination.contact_number",return_value=number),
            patch("onechat.calling.direct_agent.registered",return_value=True),
            patch.object(store,"allowed",return_value=True),
            patch("frappe.utils.get_datetime",side_effect=lambda x:x),
            patch("frappe.utils.now_datetime",return_value=NOW)):
            self.assertEqual(t.claim(actual_call,event()),"inv")
            self.assertEqual((actual_call.contact,actual_call.conversation),("contact","I"))
            self.assertEqual(invitation.status,"Claimed")
            self.assertEqual(exists.call_args_list[0].args[1]["to"],number)
            self.assertEqual(exists.call_args_list[0].args[1]["reference_name"],"I")

    def test_duplicate_number_unmatched_or_wrong_issue_never_correlates(self):
        from onechat.inbox import issue_store as store
        base = dict(issue_conversation="I", target_agent="owner", requested_by="owner", origin_flow=None)
        issue = frappe._dict(name="I",contact="contact",whatsapp_account="account",
            channel="WhatsApp",issue_access_state="Verified",status="Open",assigned_to="owner")
        for case, invite_fields, issue_fields, destination, message_exists in (
            ("no issue", {"issue_conversation":None},{}, "123456789",True),
            ("flow invite", {"origin_flow":"F"},{}, "123456789",True),
            ("other owner", {},{"assigned_to":"other"}, "123456789",True),
            ("resolved", {},{"status":"Resolved"}, "123456789",True),
            ("unverified", {},{"issue_access_state":"Review"}, "123456789",True),
            ("different account", {},{"whatsapp_account":"other"}, "123456789",True),
            ("wrong contact", {},{"contact":"other"}, "123456789",True),
            ("wrong number", {},{}, "987654321",True),
            ("unlinked message", {},{}, "123456789",False),
            ("expired", {"expires_at":NOW},{}, "123456789",True),
            ("cancelled", {"status":"Cancelled"},{}, "123456789",True),
        ):
            invitation = row(**(base|invite_fields))
            actual_call = call(contact=None)
            with (self.subTest(case=case),
                patch.object(t,"enabled_for",return_value=True),
                patch.object(ledger,"exact_contact",return_value=None),
                patch.object(frappe.db,"sql",return_value=[("inv",)]),
                patch.object(frappe,"get_doc",return_value=invitation),
                patch.object(frappe.db,"get_value",return_value=frappe._dict(dict(issue)|issue_fields)),
                patch.object(frappe.db,"exists",return_value=message_exists),
                patch("onechat.calling.issue_destination.contact_number",return_value=destination),
                patch("onechat.calling.direct_agent.registered",return_value=True),
                patch.object(store,"allowed",return_value=True),
                patch("frappe.utils.get_datetime",side_effect=lambda x:x),
                patch("frappe.utils.now_datetime",return_value=NOW)
            ):
                self.assertIsNone(t.claim(actual_call,event()))
                self.assertIsNone(actual_call.contact)
                invitation.save.assert_not_called()

    def test_history_returns_only_redacted_origin_metadata(self):
        invitation=row(status="Claimed",voice_call="call")
        with patch.object(frappe.db,"get_value",return_value=invitation):
            self.assertEqual(t.history_context(call()),{"flow":"Flow","revision":2})
            self.assertIsNone(t.history_context(call(contact="other")))
            self.assertIsNone(t.history_context(call(name="other")))

    def test_history_without_invitation_does_not_query(self):
        with patch.object(frappe.db,"get_value") as get:
            self.assertIsNone(t.history_context(call(call_invitation=None)))
            get.assert_not_called()

    def test_expiry_only_marks_still_pending_record(self):
        invitation=row(expires_at=NOW)
        claimed=row(status="Claimed",expires_at=NOW)
        with patch.object(ledger,"enabled",return_value=True),patch.object(frappe.db,"table_exists",return_value=True),patch.object(frappe,"get_all",return_value=["inv","claimed"]),patch.object(frappe,"get_doc",side_effect=[invitation,claimed]),patch("frappe.utils.now_datetime",return_value=NOW),patch("frappe.utils.get_datetime",side_effect=lambda x:x),patch.object(frappe.db,"commit") as commit:
            t.expire()
            self.assertEqual(invitation.status,"Expired")
            claimed.save.assert_not_called()
            self.assertEqual(commit.call_count,2)
