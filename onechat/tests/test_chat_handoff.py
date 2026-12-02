from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch, MagicMock

import frappe
from onechat.calling import chat_handoff as h, ledger, meta, unified
from onechat.calling.graph import GraphError
from onechat.calling.publish import validate_publish
from onechat.calling.runner import run_graph, CallStopped
from onechat.calling.simulator import simulate_graph
from onechat.tests.test_ivr_runner import Fake
from onechat.tests.test_unified_voice import canvas, compile, node


NOW = datetime(2026,12,2,12,0)


def graph():
    return {"version":2,"entry_node":"handoff","nodes":[
        {"id":"handoff","type":"continue_chat","config":{"message":"Please reply to our team."}}],
        "edges":[]}


def call(**kwargs):
    doc=MagicMock()
    fields={"name":"call","status":"IVR","contact":"contact","account":"account","peer":"123456789",
            "phone_id":"123","call_id":"provider","first_agent_at":None,"chat_handoff_status":None,
            "chat_handoff_until":NOW+timedelta(minutes=5),"chat_handoff_text":"Hi"}
    fields.update(kwargs)
    for k,v in fields.items(): setattr(doc,k,v)
    return doc


class TestHandoff(TestCase):
    def fake(self, digits="", available=True):
        fake=Fake(digits)
        fake.chat_available=lambda:available
        fake.request_chat=MagicMock()
        return fake

    def run_fake(self, fake, **kw):
        return run_graph(graph(),fake,clock=fake.clock,sleep=fake.sleep,**kw)

    def test_confirmed_key_creates_only_request(self):
        fake=self.fake("1")
        self.assertEqual(self.run_fake(fake),"chat_requested")
        fake.request_chat.assert_called_once_with("Please reply to our team.")
        self.assertIn(("play",h.PROMPT),fake.events)
        self.assertNotIn(("trace","digit:1"),fake.events)

    def test_no_implicit_consent(self):
        for digits in ("2","9",""):
            fake=self.fake(digits)
            self.assertEqual(self.run_fake(fake),"ended")
            fake.request_chat.assert_not_called()

    def test_disabled_account_no_prompt(self):
        fake=self.fake("1",False)
        self.assertEqual(self.run_fake(fake),"ended")
        self.assertFalse(any(e[0]=="play" for e in fake.events))
        fake.request_chat.assert_not_called()

    def test_failed_prompt_never_requests_chat(self):
        fake=self.fake("1")
        fake.playback=lambda:"failed"
        with self.assertRaises(CallStopped): self.run_fake(fake)
        fake.request_chat.assert_not_called()

    def test_time_limit_prevents_request(self):
        fake=self.fake("1")
        with self.assertRaises(CallStopped): self.run_fake(fake,budget=0)
        fake.request_chat.assert_not_called()

    def test_validate_literal_only(self):
        for config in ({},{"message":""},{"message":"{{name}}"},{"message":"hi","to":"other"},{"message":"x"*1025}):
            with self.assertRaises(GraphError): h.validate(config)
        self.assertEqual(h.validate({"message":"Hello"}),"Hello")

    def test_terminal_no_outgoing_edges(self):
        g=graph();g["nodes"].append({"id":"end","type":"hangup","config":{}})
        g["edges"]=[{"from":"handoff","to":"end"}]
        with self.assertRaises(GraphError): validate_publish(g,lambda _:True,lambda _:True)

    def test_native_compiler_accepts_handoff(self):
        g=canvas();g["nodes"][-1]=node("no","voice_continue_chat",message="Hello")
        self.assertEqual(compile(g)["nodes"][-1]["type"],"continue_chat")

    def test_simulation_uses_explicit_consent_outcomes(self):
        run=lambda outcomes:simulate_graph(graph(),outcomes,datetime.now(timezone.utc),lambda _:None,lambda _:True)
        self.assertEqual(run([])["options"],["confirm_chat","decline_chat","no_input"])
        self.assertEqual(run(["confirm_chat"])["status"],"chat_requested")
        for outcome in ("decline_chat","no_input"):
            self.assertEqual(run([outcome])["status"],"ended")
        with self.assertRaises(GraphError):run(["digit:1"])

    def test_account_flag_explicit(self):
        with patch.object(ledger,"account_enabled",return_value=True),patch("onechat.calling.settings.feature",side_effect=lambda account,field: account=="account" and field=="voice_chat_handoff"):
            self.assertTrue(h.enabled_for("account"))
            self.assertFalse(h.enabled_for("other"))
        with patch.object(ledger,"account_enabled",return_value=False),patch("onechat.calling.settings.feature",side_effect=lambda account,field: account=="account" and field=="voice_chat_handoff"):
            self.assertFalse(h.enabled_for("account"))

    def test_stage_requires_ivr_owner(self):
        with patch.object(h,"enabled_for",return_value=True):
            for doc in (call(status="Connected"),call(first_agent_at=NOW),call(contact=None),call(chat_handoff_status="Sent")):
                self.assertFalse(h.stage(doc,"Hello"))

    def test_stage_creates_single_expiring_request(self):
        doc=call()
        with patch.object(h,"enabled_for",return_value=True),patch("frappe.utils.now_datetime",return_value=NOW),patch("frappe.utils.add_to_date",return_value=NOW+timedelta(minutes=5)):
            self.assertTrue(h.stage(doc,"Hello"))
            self.assertEqual(doc.chat_handoff_status,"Pending")
            self.assertEqual(doc.chat_handoff_until,NOW+timedelta(minutes=5))
            self.assertFalse(h.stage(doc,"Another"))
            self.assertEqual(doc.chat_handoff_text,"Hello")

    def test_media_closes_even_if_provider_fails(self):
        with patch.object(frappe,"get_doc",return_value=SimpleNamespace(phone_id="123")),patch.object(meta,"send",side_effect=RuntimeError),patch.object(ledger,"control",return_value={"ok":True}) as control:
            with self.assertRaises(RuntimeError):h.finish_media(call())
            control.assert_called_once()
            self.assertEqual(control.call_args.args[1],"close")

    def test_worker_claim_committed_before_external_effects(self):
        doc=call(status="Completed",chat_handoff_status="Pending")
        final=call(status="Completed",chat_handoff_status="Processing")
        with patch.object(ledger,"lock",side_effect=[doc,final]),patch.object(h,"enabled_for",return_value=True),patch("frappe.utils.now_datetime",return_value=NOW),patch("frappe.utils.get_datetime",side_effect=lambda x:x),patch.object(frappe.db,"commit") as commit,patch.object(h,"finish_media") as media,patch.object(h,"deliver",return_value="Message") as deliver:
            def check_order(_):
                self.assertEqual(doc.chat_handoff_status,"Processing")
                self.assertEqual(commit.call_count,1)
            media.side_effect=check_order
            h.run("call")
            deliver.assert_called_once_with(doc)
            self.assertEqual(final.chat_handoff_status,"Sent")
            self.assertEqual(final.chat_handoff_message,"Message")
            self.assertIsNone(final.chat_handoff_text)

    def test_failed_media_never_sends(self):
        doc=call(status="Completed",chat_handoff_status="Pending")
        final=call(chat_handoff_status="Processing")
        with patch.object(ledger,"lock",side_effect=[doc,final]),patch.object(h,"enabled_for",return_value=True),patch("frappe.utils.now_datetime",return_value=NOW),patch("frappe.utils.get_datetime",side_effect=lambda x:x),patch.object(h,"finish_media",side_effect=RuntimeError),patch.object(h,"deliver") as deliver:
            h.run("call")
            deliver.assert_not_called()
            self.assertEqual(final.chat_handoff_status,"Failed")

    def test_ambiguous_send_never_retried(self):
        doc=call(status="Completed",chat_handoff_status="Pending")
        final=call(chat_handoff_status="Processing")
        with patch.object(ledger,"lock",side_effect=[doc,final,final]),patch.object(h,"enabled_for",return_value=True),patch("frappe.utils.now_datetime",return_value=NOW),patch("frappe.utils.get_datetime",side_effect=lambda x:x),patch.object(h,"finish_media"),patch.object(h,"deliver",side_effect=RuntimeError) as deliver:
            h.run("call")
            self.assertEqual(final.chat_handoff_status,"Uncertain")
            h.run("call")
            deliver.assert_called_once()

    def test_expired_or_agent_owned_request_no_message(self):
        for doc in (call(status="Completed",chat_handoff_status="Pending",chat_handoff_until=NOW),call(status="Completed",chat_handoff_status="Pending",first_agent_at=NOW)):
            with patch.object(ledger,"lock",return_value=doc),patch.object(h,"enabled_for",return_value=True),patch("frappe.utils.now_datetime",return_value=NOW),patch("frappe.utils.get_datetime",side_effect=lambda x:x),patch.object(ledger,"terminate_media") as close,patch.object(h,"deliver") as deliver:
                h.run("call")
                if doc.first_agent_at:
                    close.assert_not_called()
                else:
                    close.assert_called_once_with("call")
                deliver.assert_not_called()
                self.assertEqual(doc.chat_handoff_status,"Expired")

    def test_nonpending_no_network(self):
        for status in ("Sent","Failed","Uncertain","Expired","Processing"):
            with patch.object(ledger,"lock",return_value=call(chat_handoff_status=status)),patch.object(h,"finish_media") as close,patch.object(h,"deliver") as deliver:
                h.run("call")
                close.assert_not_called();deliver.assert_not_called()

    def test_media_close_acknowledgement_required(self):
        with patch.object(frappe,"get_doc",return_value=SimpleNamespace(phone_id="123")),patch.object(meta,"send"),patch.object(ledger,"control",return_value={"ok":False}):
            with self.assertRaises(GraphError):
                h.finish_media(call())

    def test_account_change_still_closes_local_media_without_wrong_provider_request(self):
        with patch.object(frappe,"get_doc",return_value=SimpleNamespace(phone_id="999")),patch.object(meta,"send") as send,patch.object(ledger,"control",return_value={"ok":True}) as control:
            with self.assertRaises(GraphError):
                h.finish_media(call())
            send.assert_not_called()
            control.assert_called_once()

    def test_connected_agent_is_not_disconnected_by_stale_request(self):
        doc=call(status="Connected",chat_handoff_status="Pending",first_agent_at=NOW)
        with patch.object(ledger,"lock",return_value=doc),patch.object(ledger,"terminate_media") as close,patch.object(h,"deliver") as deliver:
            h.run("call")
            close.assert_not_called()
            deliver.assert_not_called()
            self.assertEqual(doc.chat_handoff_status,"Expired")
