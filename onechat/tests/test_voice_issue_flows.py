"""Regression tests for native voice issue effects; no live call or data writes."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import frappe
from onechat.calling import unified, voice_issue, graph, runner, simulator
from onechat.tests.test_ivr_runner import Fake


def canvas(kind, config, ports=("default", "error")):
    return {"nodes": [
        {"id": "trigger", "data": {"nodeType": "voice_call_trigger", "config": {}}},
        {"id": "step", "data": {"nodeType": kind, "config": config}},
        *[{"id": "end" + str(i), "data": {"nodeType": "voice_hangup", "config": {"prompt": port}}}
          for i, port in enumerate(ports)]],
        "edges": [{"source": "trigger", "target": "step"}, *[
            {"source": "step", "sourceHandle": port, "target": "end" + str(i)} for i, port in enumerate(ports)]]}


def compile(kind, cfg, ports=("default", "error")):
    return unified.compile_graph(canvas(kind, cfg, ports), lambda _: True, lambda _: True, user_exists=lambda _: True)


class TestVoiceIssueFlowGraph(TestCase):
    def test_all_native_steps_compile(self):
        for kind, cfg in [
            ("voice_issue_create", {"subject": "Orders"}),
            ("voice_issue_select", {"mode": "current"}),
            ("voice_issue_subject", {"subject": "Billing"}),
            ("voice_issue_assign", {"mode": "agent", "agent": "agent@example.test"}),
            ("voice_issue_assign", {"mode": "team", "team": "Support"}),
            ("voice_issue_split", {"subject": "New topic"}),
            ("voice_issue_link", {"mode": "previous"}),
            ("voice_issue_resolve", {}),
        ]:
            with self.subTest(kind=kind):
                self.assertIn(compile(kind, cfg)["nodes"][0]["type"], voice_issue.ACTIONS)
        self.assertEqual(compile("voice_issue_selection", {"prompt": "Press one or two"}, ("existing", "new", "error"))["nodes"][0]["type"], voice_issue.SELECTOR)
        self.assertEqual(compile("voice_continue_flow", {"flow": "chat"}, ())["nodes"][0]["type"], "continue_flow")

    def test_error_output_required(self):
        with self.assertRaises(graph.GraphError):
            compile("voice_issue_create", {"subject": "Orders"}, ("default",))
        with self.assertRaises(graph.GraphError):
            compile("voice_issue_selection", {"prompt": "Press one"}, ("existing", "new"))

    def test_reject_unverified_modes_and_dynamic_sensitive_config(self):
        for kind, cfg in [
            ("voice_issue_select", {"mode": "latest"}),
            ("voice_issue_subject", {"subject": "{{contact.name}}"}),
            ("voice_issue_create", {"subject": "x", "contact": "Other"}),
            ("voice_issue_assign", {"mode": "agent", "agent": ""}),
            ("voice_issue_select", {"mode": "reference", "prompt": "Enter reference", "retries": 8}),
            ("voice_continue_flow", {"flow": "chat", "version": 4}),
        ]:
            with self.subTest(kind=kind), self.assertRaises(graph.GraphError):
                compile(kind, cfg, () if kind == "voice_continue_flow" else ("default", "error"))

    def test_reference_is_numeric_stable_and_collision_safe(self):
        a, b = SimpleNamespace(name="a"), SimpleNamespace(name="b")
        ref = voice_issue.reference(a.name)
        self.assertTrue(voice_issue.valid_reference(ref))
        self.assertIs(voice_issue.by_reference([a, b], ref), a)
        self.assertIsNone(voice_issue.by_reference([a, b], "123"))
        with patch.object(voice_issue, "reference", return_value=ref):
            self.assertIsNone(voice_issue.by_reference([a, b], ref))
        self.assertIsNone(voice_issue.by_reference([a] * 501, ref))

    def run_fake(self, compiled, fake):
        return runner.run_graph(compiled, fake, clock=fake.clock, sleep=fake.sleep)

    def test_action_success_and_error(self):
        compiled = compile("voice_issue_create", {"subject": "Orders"})
        for success in (True, False):
            fake = Fake()
            calls = []
            fake.issue_action = lambda *args: calls.append(args) or success
            self.assertEqual(self.run_fake(compiled, fake), "ended")
            self.assertEqual(calls, [("issue_create", {"subject": "Orders"})])
            self.assertIn(("play", "default" if success else "error"), fake.events)

    def test_reference_passed_only_to_effect_not_trace(self):
        ref = voice_issue.reference("issue-A")
        compiled = compile("voice_issue_select", {"mode": "reference", "prompt": "Enter reference", "retries": 0})
        fake = Fake(ref)
        calls = []
        fake.issue_action = lambda *args: calls.append(args) or True
        self.assertEqual(self.run_fake(compiled, fake), "ended")
        self.assertEqual(calls[0][2], ref)
        self.assertNotIn(ref, str(fake.events))

    def test_selector_and_simulator_take_same_branch(self):
        compiled = compile("voice_issue_selection", {"prompt": "Press one or two", "retries": 0}, ("existing", "new", "error"))
        for digits, port in [("1", "existing"), ("2", "new"), ("9", "error")]:
            fake = Fake(digits)
            self.assertEqual(self.run_fake(compiled, fake), "ended")
            self.assertIn(("play", port), fake.events)
            simulated = simulator.simulate_graph(compiled, [port], datetime.now(timezone.utc), lambda _: None, lambda _: True)
            self.assertEqual(simulated["status"], "ended")
            self.assertEqual(simulated["trace"][-1]["node"], "end" + str(("existing", "new", "error").index(port)))

    def test_continue_flow_requires_consent(self):
        compiled = compile("voice_continue_flow", {"flow": "chat"}, ())
        for digit, accepted in [("1", True), ("2", False)]:
            fake = Fake(digit)
            fake.flow_available = lambda cfg: True
            requests = []
            fake.request_flow = requests.append
            self.assertEqual(self.run_fake(compiled, fake), "chat_requested" if accepted else "ended")
            self.assertEqual(len(requests), int(accepted))


class TestVoiceIssueScope(TestCase):
    def test_exact_reference_filters_contact_and_account(self):
        call = frappe._dict(contact="C", account="A")
        target = frappe._dict(name="I", subject="Billing", status="Open")
        with (patch.object(frappe,"get_all",return_value=[target]) as listing,
              patch.object(frappe.db,"get_value",return_value=target) as lookup):
            result = voice_issue.choose(call, {"mode":"reference"}, voice_issue.reference("I"), None)
        self.assertEqual(result.name, "I")
        self.assertEqual(listing.call_args.kwargs["filters"]["contact"], "C")
        self.assertEqual(lookup.call_args.args[1]["whatsapp_account"], "A")
        self.assertEqual(lookup.call_args.args[1]["issue_access_state"], "Verified")
        self.assertTrue(lookup.call_args.kwargs["for_update"])

    def test_ambiguous_subject_fails(self):
        call = frappe._dict(contact="C", account="A")
        rows = [frappe._dict(name=x,subject="Billing") for x in ("I","J")]
        with (patch.object(frappe,"get_all",return_value=rows),
              patch.object(frappe.db,"get_value") as lookup):
            self.assertIsNone(voice_issue.choose(call, {"mode":"subject","subject":"Billing"}, None, None))
        lookup.assert_not_called()

    def test_unmatched_or_inactive_caller_cannot_mutate(self):
        from onechat.calling import ledger
        from onechat.inbox import issue_store
        call = frappe._dict(status="IVR", contact="C", account="A", peer="12345678", ivr_started_at="now")
        with (patch.object(ledger,"lock",return_value=call),
              patch.object(ledger,"account_enabled",return_value=True),
              patch.object(ledger,"exact_contact",return_value="OTHER"),
              patch.object(issue_store,"create") as create,
              patch.object(frappe.db,"rollback")):
            self.assertFalse(voice_issue.apply("call","issue_create",{"subject":"x"}))
        create.assert_not_called()

    def test_scope_does_not_lookup_latest(self):
        call = frappe._dict(contact="C", account="A", conversation="I")
        with patch.object(frappe.db,"get_value",return_value=None) as lookup:
            self.assertIsNone(voice_issue.scope(call))
        self.assertEqual(lookup.call_args.args[1], {"name":"I","contact":"C","whatsapp_account":"A","issue_access_state":"Verified"})


class TestScopedCrossChannel(TestCase):
    def test_route_scope_does_not_use_legacy_visibility(self):
        from onechat.calling import invitation_route
        from onechat.inbox import issue_store, accounts, visibility
        from onechat.workspace import numbers, session
        issue = frappe._dict(name="I", contact="C", whatsapp_account="A")
        with (patch.object(session, "can_use_app", return_value=True),
              patch.object(session, "can_read", return_value=True),
              patch.object(accounts, "can_use", return_value=True),
              patch.object(numbers, "hidden", return_value=[]),
              patch.object(issue_store, "allowed", return_value=True),
              patch.object(visibility, "can_see", return_value=False) as legacy,
              patch.object(frappe.db, "get_value", return_value=issue) as lookup):
            self.assertTrue(invitation_route.authorized("A", "C", {"native:Voice": {}}, "agent", "I"))
        legacy.assert_not_called()
        self.assertEqual(lookup.call_args.args[1]["name"], "I")
        self.assertEqual(lookup.call_args.args[1]["contact"], "C")

    def test_bot_cta_link_and_scope_preserved(self):
        from unittest.mock import MagicMock
        from onechat.calling import flow_invitation as inv, invitation_tracking as tracking
        from onechat.inbox import contact_accounts
        row = SimpleNamespace(disable=0, channel="WhatsApp", whatsapp_account="A", wa_number="123456789")
        issue = frappe._dict(name="I", contact="C", whatsapp_account="A")
        run = SimpleNamespace(session=SimpleNamespace(name="S", issue_conversation="I"))
        record = SimpleNamespace(name="R")
        doc = MagicMock(name="message")
        doc.name, doc.message_id, doc.status = "M","provider","Success"
        token = "ocj_"+"a"*48
        config = {"text":"Call us","button":"Call now","ttl_minutes":15}
        with (patch.object(frappe,"session",SimpleNamespace(user="agent")),
              patch.object(inv,"enabled_for",return_value=True),
              patch.object(inv,"scoped_issue",return_value=issue),
              patch.object(frappe,"get_doc",side_effect=[row,doc]),
              patch.object(contact_accounts,"rows_of",return_value=[SimpleNamespace(account="A")]),
              patch.object(contact_accounts,"window_open",return_value=True),
              patch.object(tracking,"enabled_for",return_value=True),
              patch.object(tracking,"begin",return_value=(record, token)),
              patch.object(tracking,"mark") as mark,
              patch.object(inv,"validate_message") as validate):
            self.assertEqual(inv.create_invitation("C","A",config,"agent",(run,"step")),"M")
            self.assertEqual(doc.update.call_args.args[0]["issue_conversation"],"I")
            self.assertEqual(doc.update.call_args.args[0]["reference_doctype"],"OneChat Conversation")
            doc.insert.assert_called_once_with(ignore_permissions=True)
            mark.assert_called_once_with(record,"Invited","M")
            validate.assert_called_once_with(doc)
        self.assertIsNone(frappe.flags.get("onechat_issue_flow_invite_scope"))

    def test_handoff_flow_rejects_republication_and_busy_session(self):
        from onechat.calling import chat_handoff
        from onechat.automation import composition, run_as
        from onechat.inbox import contact_accounts
        from onechat.workspace import session
        doc = frappe._dict(contact="C",account="A",conversation="I")
        issue = frappe._dict(name="I")
        with (patch.object(chat_handoff,"authorized_issue",return_value=issue),
              patch.object(run_as,"automation_user",return_value="agent"),
              patch.object(composition,"published",return_value=(frappe._dict(name="chat"),None,2,{"channel":"WhatsApp"})),
              patch.object(session,"can_read",return_value=True),
              patch.object(contact_accounts,"rows_of",return_value=[SimpleNamespace(account="A")]),
              patch.object(contact_accounts,"window_open",return_value=True),
              patch.object(frappe.db,"exists",side_effect=[True,True])):
            self.assertIsNone(chat_handoff.flow_target(doc,{"flow":"chat","version":1}))
            self.assertIsNone(chat_handoff.flow_target(doc,{"flow":"chat","version":2}))

    def test_handoff_worker_records_session_not_fake_message(self):
        from datetime import timedelta
        from unittest.mock import MagicMock
        from onechat.calling import chat_handoff, ledger
        from onechat.tests.test_chat_handoff import NOW, call
        doc=call(status="Completed",chat_handoff_status="Pending",chat_handoff_flow="chat")
        final=call(status="Completed",chat_handoff_status="Processing")
        with (patch.object(ledger,"lock",side_effect=[doc,final]),
              patch.object(chat_handoff,"enabled_for",return_value=True),
              patch("frappe.utils.now_datetime",return_value=NOW),
              patch("frappe.utils.get_datetime",side_effect=lambda x:x),
              patch.object(frappe.db,"commit"),
              patch.object(chat_handoff,"finish_media"),
              patch.object(chat_handoff,"deliver",return_value=("SESSION","Waiting"))):
            chat_handoff.run("call")
        self.assertEqual(final.chat_handoff_status,"Flow started")
        self.assertEqual(final.chat_handoff_flow_session,"SESSION")
        self.assertIsNone(final.chat_handoff_message)

    def test_prompt_readiness_includes_new_input_and_consent_nodes(self):
        from onechat.calling import settings, chat_handoff
        graphs={"native:voice":{"nodes":[
            {"type":"issue_selection","config":{"prompt":"Select"}},
            {"type":"issue_select","config":{"mode":"reference","prompt":"Reference"}},
            {"type":"issue_select","config":{"mode":"subject","prompt":"Unused"}},
            {"type":"continue_flow","config":{"flow":"chat","version":1}},
        ]}}
        with (patch.object(frappe,"local",SimpleNamespace(site="test.local"),create=True),
              patch("onechat.calling.client.request_voice",return_value={"cached":3,"invalid":0,"missing":0}) as req):
            self.assertEqual(settings.prompt_asset_readiness(True,"ok",graphs)[0],"ok")
            self.assertEqual(set(req.call_args.kwargs["prompts"]),{"Select","Reference",chat_handoff.PROMPT})


    def test_reference_bind_invalidates_previous_and_new_owner_only(self):
        from onechat.calling import ledger
        from onechat.inbox import issue_store
        call = frappe._dict(name="CALL")
        old, new = frappe._dict(name="I",assigned_to="old"),frappe._dict(name="J",assigned_to="new")
        with (patch.object(frappe.db,"set_value") as write,
              patch.object(issue_store.visibility,"invalidate_access") as invalidate):
            voice_issue.bind(call,new,old)
        write.assert_called_once_with(ledger.CALL,"CALL","conversation","J",update_modified=False)
        invalidate.assert_called_once_with(["new","old"])

    def test_chat_reference_lookup_cannot_cross_assignment(self):
        from onechat.automation import steps
        from onechat.inbox import issue_store as store
        old = frappe._dict(name="I",contact="C",whatsapp_account="A",assigned_to="owner",team="T")
        other = frappe._dict(name="J",contact="C",whatsapp_account="A",assigned_to="other",team="T",issue_access_state="Verified")
        with (patch.object(steps,"text_of",return_value=voice_issue.reference("J")),
              patch.object(frappe,"get_all",return_value=[other]),
              patch.object(frappe.db,"get_value",return_value=other),
              patch.object(store,"deny",side_effect=frappe.PermissionError)):
            with self.assertRaises(frappe.PermissionError):
                steps.issue_target(SimpleNamespace(),old,{"mode":"reference"})
