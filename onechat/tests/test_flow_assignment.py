from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from onechat.calling import flow_assignment as a, ledger, agent, direct_agent
from onechat.inbox import visibility
from onechat.workspace import session

def call(**kw):
    return SimpleNamespace(**dict(dict(name="call",status="Connected",agent="agent",
        contact="contact",account="account",last_handoff_at="epoch",
        assign_on_connect=1,assignment_outcome=None),**kw))

def row(**kw):
    return SimpleNamespace(**dict(dict(name="contact",disable=0,channel="WhatsApp",
        whatsapp_account="account",conversation_status="Open",resolved_at=None,
        assigned_to=None,team=None),**kw))

class TestAssignment(TestCase):
    def test_opt_in_and_claim_gate(self):
        self.assertTrue(a.pending(call()))
        for kwargs in ({"assign_on_connect":0},{"status":"Queued"},
                       {"agent":None},{"assignment_outcome":"Assigned"}):
            self.assertFalse(a.pending(call(**kwargs)))

    def test_never_replace_owner_or_resolved(self):
        self.assertEqual(a.outcome(call(),row(assigned_to="other")),"Already assigned")
        self.assertEqual(a.outcome(call(),row(conversation_status="Resolved")),"Resolved")
        self.assertEqual(a.outcome(call(),row(whatsapp_account="different")),"Ineligible")

    def test_permissions_and_team(self):
        with patch.object(agent,"account_enabled",return_value=True),patch.object(direct_agent,"registered",return_value=True),patch.object(agent,"visible",return_value=True),patch.object(session,"can",return_value=True),patch.object(visibility,"teams_of",return_value=["A"]):
            self.assertEqual(a.outcome(call(),row(team="A")),"Assigned")
            self.assertEqual(a.outcome(call(),row(team="B")),"Ineligible")
            with patch.object(session,"can",return_value=False):
                self.assertEqual(a.outcome(call(),row()),"Ineligible")

    def test_media_not_connected_never_locks_or_writes(self):
        with patch.object(a.frappe,"get_doc",return_value=call()),patch.object(ledger,"control",return_value={"agent":"connecting","agent_ice":"checking"}),patch.object(ledger,"lock") as lock,patch.object(a.frappe.db,"set_value") as write:
            a.apply("call")
            lock.assert_not_called()
            write.assert_not_called()

    def test_stale_handoff_never_assigns(self):
        with patch.object(a.frappe,"get_doc",return_value=call()),patch.object(ledger,"control",return_value={"agent":"connected","agent_ice":"completed"}),patch.object(ledger,"lock",return_value=call(last_handoff_at="new")),patch.object(a.frappe.db,"set_value") as write:
            a.apply("call")
            write.assert_not_called()

    def test_existing_owner_records_outcome_only(self):
        with patch("onechat.inbox.issue_security.managed",return_value=False),patch.object(a.frappe,"get_doc",return_value=call()),patch.object(ledger,"control",return_value={"agent":"connected","agent_ice":"connected"}),patch.object(ledger,"lock",return_value=call()),patch.object(a.frappe.db,"get_value",return_value=row(assigned_to="other")),patch.object(a.frappe.db,"set_value") as write:
            self.assertEqual(a.apply("call"),"Already assigned")
            write.assert_called_once_with(ledger.CALL,"call",{"assignment_outcome":"Already assigned","assign_on_connect":0},update_modified=False)

    def test_schedule_after_commit(self):
        with patch.object(a.frappe.db,"after_commit") as hook,patch.object(a.frappe,"enqueue") as enqueue:
            a.schedule(call(assign_on_connect=0))
            hook.add.assert_not_called()
            a.schedule(call())
            enqueue.assert_not_called()
            callback=hook.add.call_args.args[0]
            callback()
            self.assertEqual(enqueue.call_args.kwargs["name"],"call")
            self.assertTrue(enqueue.call_args.kwargs["deduplicate"])
