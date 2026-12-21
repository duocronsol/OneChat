"""Regression coverage for terminal resolution, exact survey and stale controls."""
import json
from unittest.mock import Mock, patch

import frappe
from frappe.utils import now_datetime

from onechat.inbox import issue_store as store, issue_survey as survey, issue_ingress, issue_selector
from onechat.tests.compat import UnitTestCase


class TestResolution(UnitTestCase):
    def row(self):
        return frappe._dict(name="ISSUE", contact="CONTACT", whatsapp_account="ACCOUNT",
            assigned_to="OWNER", status="Open", issue_access_state="Verified", opened_at=now_datetime())

    def config(self, **extra):
        return dict(require_reason=True, require_note=True, reasons=["Answered", "Duplicate"],
            waiting=True, when_waiting="Ask to confirm", only_owner=True, is_admin=False, **extra)

    def test_reason_note_and_waiting_are_required(self):
        with patch.object(store, "resolution_rules", return_value=self.config()):
            for reason, note, force in [("", "Note", 1), ("Incorrect", "Note", 1), ("Answered", "", 1), ("Answered", "Note", 0)]:
                with self.assertRaises(frappe.ValidationError):
                    store.check_resolution(self.row(), "OWNER", reason, note, force)
            self.assertEqual(store.check_resolution(self.row(), "OWNER", "Answered", "<b>Done</b>", 1), ("Answered", "Done"))

    def test_close_persists_reason_and_queues_survey_only(self):
        row = self.row()
        with (patch.object(frappe.db, "set_value") as write,
              patch("onechat.automation.engine.stop_open_sessions") as stop,
              patch.object(issue_selector, "cancel_for_issue") as cancel,
              patch.object(survey, "queue") as queue,
              patch("onechat.inbox.issue_events.publish")):
            store.close_locked(row, "OWNER", "Answered", "Fixed")
        values = write.call_args.args[2]
        self.assertEqual((values["status"], values["resolution_reason"], values["resolution_note"]), ("Resolved", "Answered", "Fixed"))
        stop.assert_called_once()
        cancel.assert_called_once_with("ISSUE", "CONTACT", "ACCOUNT")
        queue.assert_called_once_with("ISSUE")

    def test_resolution_uses_exact_issue_waiting_frontier(self):
        with (patch("onechat.inbox.conversations.resolve_config", return_value={}),
              patch.object(store.session, "is_admin", return_value=False),
              patch.object(frappe.db, "get_value", return_value="Incoming") as read):
            result=store.resolution_rules(self.row(), "OWNER")
        self.assertTrue(result["waiting"])
        self.assertEqual(read.call_args.args[1]["issue_conversation"],"ISSUE")
        self.assertEqual(read.call_args.args[1]["whatsapp_account"],"ACCOUNT")


class TestSurvey(UnitTestCase):
    nonce="a"*32

    def row(self, **kwargs):
        return frappe._dict(name="ISSUE", contact="CONTACT", whatsapp_account="ACCOUNT",
            status="Resolved", issue_access_state="Verified", csat_score=0,
            csat_asked_at=now_datetime(), csat_delivery_state="Sent",
            csat_token_hash=survey.digest(self.nonce), csat_message="PROMPT", csat_reply_message=None, **kwargs)

    def doc(self, token=None, quote="PROVIDER"):
        doc=frappe._dict(name="REPLY",type="Incoming",content_type="button",buttons=json.dumps({"reply_id":token or "csat_i_"+self.nonce+"_3"}),
            reply_to_message_id=quote)
        doc.flags=frappe._dict()
        return doc

    def prompt(self):
        return frappe._dict(type="Outgoing",content_type="interactive",source="Auto reply",
            message_id="PROVIDER",issue_conversation="ISSUE",issue_route_state="Linked",
            whatsapp_contact="CONTACT",whatsapp_account="ACCOUNT",
            buttons=json.dumps([{"id":"csat_i_"+self.nonce+"_3","title":"Great"}]))

    def test_valid_rating_records_exact_closed_issue_no_routing(self):
        doc=self.doc()
        with (patch.object(store,"lock_contact"),
              patch.object(frappe.db,"get_value",side_effect=[self.row(),self.prompt()]) as read,
              patch.object(frappe.db,"set_value") as write,
              patch.object(frappe,"enqueue") as enq,
              patch("onechat.inbox.issue_events.publish")):
            self.assertTrue(survey.consume(doc,"CONTACT","ACCOUNT"))
        self.assertTrue(doc.flags.onechat_survey)
        self.assertEqual(doc.issue_conversation,"ISSUE")
        self.assertEqual(read.call_args_list[0].args[1]["whatsapp_account"],"ACCOUNT")
        self.assertEqual(read.call_args_list[0].args[1]["csat_token_hash"],survey.digest(self.nonce))
        self.assertEqual(write.call_args.args[2]["csat_score"],3)
        enq.assert_called_once()
        self.assertIn("thank",enq.call_args.args[0])

    def test_cross_account_or_unknown_token_is_control_not_new_chat(self):
        doc=self.doc()
        with (patch.object(store,"lock_contact"),
              patch.object(frappe.db,"get_value",return_value=None),
              patch.object(frappe.db,"set_value") as write,
              patch.object(frappe,"enqueue") as enq):
            self.assertTrue(survey.consume(doc,"CONTACT","OTHER"))
        self.assertEqual(doc.issue_route_state,"Control")
        write.assert_called_once()
        enq.assert_not_called()

    def test_wrong_prompt_reply_does_not_score(self):
        doc=self.doc(quote="WRONG")
        with (patch.object(store,"lock_contact"),
              patch.object(frappe.db,"get_value",side_effect=[self.row(),self.prompt()]),
              patch.object(frappe.db,"set_value") as write,
              patch.object(frappe,"enqueue") as enq):
            self.assertTrue(survey.consume(doc,"CONTACT","ACCOUNT"))
        self.assertEqual(doc.issue_route_state,"Control")
        write.assert_called_once()
        enq.assert_not_called()

    def test_ambiguous_legacy_rating_is_control(self):
        doc=self.doc("csat_3")
        with (patch.object(frappe.db,"set_value"),patch.object(frappe.db,"get_value") as lookup):
            self.assertTrue(survey.consume(doc,"CONTACT","ACCOUNT"))
        self.assertEqual(doc.issue_route_state,"Control")
        lookup.assert_not_called()

    def test_repeat_rating_cannot_overwrite(self):
        row=self.row();row.csat_score=1
        with (patch.object(store,"lock_contact"),patch.object(frappe.db,"get_value",return_value=row),
              patch.object(frappe.db,"set_value") as write,patch.object(frappe,"enqueue") as enq):
            survey.consume(self.doc(),"CONTACT","ACCOUNT")
        write.assert_called_once()
        enq.assert_not_called()

    def test_queue_only_once_and_only_after_commit(self):
        row=self.row();row.csat_asked_at=None;row.csat_delivery_state=None
        with (patch.object(frappe.db,"get_value",return_value=row),
              patch.object(survey.service,"settings",return_value={"csat_enabled":1}),
              patch.object(survey,"state") as state,patch.object(frappe,"enqueue") as enq):
            survey.queue("ISSUE")
        self.assertEqual(state.call_args.args,("ISSUE","Queued"))
        enq.assert_called_once()
        self.assertTrue(enq.call_args.kwargs["enqueue_after_commit"])
        row.csat_delivery_state="Queued"
        with (patch.object(frappe.db,"get_value",return_value=row),patch.object(frappe,"enqueue") as enq):
            survey.queue("ISSUE")
        enq.assert_not_called()

    def test_closed_issue_stale_button_is_not_routed(self):
        row=frappe._dict(name="MSG",type="Incoming",content_type="button",buttons=json.dumps({"reply_id":"new_issue"}),
            whatsapp_contact="CONTACT",whatsapp_account="ACCOUNT",issue_route_state=None,reply_to_message_id="OLD")
        with (patch.object(store,"lock_contact"),patch.object(frappe.db,"get_value",side_effect=[row,"OLD-ISSUE","Resolved"]),
              patch.object(frappe.db,"set_value") as write,patch.object(store,"route_message") as route):
            result=issue_ingress.route("MSG","CONTACT","ACCOUNT")
        self.assertEqual(result["reason"],"stale_button")
        route.assert_not_called()
        write.assert_called_once()

    def test_delivery_claim_and_three_exact_account_buttons(self):
        queued=self.row(); queued.csat_delivery_state="Queued"; queued.csat_asked_at=None
        sending=self.row(); sending.csat_delivery_state="Sending"
        outgoing=Mock(name="outgoing"); outgoing.status="Success"; outgoing.message_id="PROVIDER"
        outgoing.name="PROMPT"; outgoing.flags=frappe._dict()
        with (patch.object(store,"lock_contact"),
              patch.object(frappe.db,"get_value",side_effect=[queued,queued,sending]),
              patch.object(survey,"transport",return_value=("15555555555",None)),
              patch.object(survey.service,"settings",return_value={"csat_enabled":1}),
              patch.object(survey.secrets,"token_hex",return_value=self.nonce),
              patch.object(survey,"state") as state,patch.object(frappe.db,"commit") as commit,
              patch.object(frappe,"get_doc",return_value=outgoing) as create,
              patch("onechat.inbox.issue_events.publish")):
            survey.deliver("ISSUE")
        self.assertEqual([c.args[1] for c in state.call_args_list],["Sending","Sent"])
        commit.assert_called_once()
        payload=create.call_args.args[0]
        self.assertEqual((payload["issue_conversation"],payload["whatsapp_contact"],payload["whatsapp_account"]),("ISSUE","CONTACT","ACCOUNT"))
        self.assertEqual({b["id"] for b in json.loads(payload["buttons"])},{f"csat_i_{self.nonce}_{n}" for n in [1,2,3]})
        self.assertTrue(outgoing.flags.onechat_issue_survey_writer)
        outgoing.insert.assert_called_once_with(ignore_permissions=True)

    def test_closed_reply_window_does_not_send(self):
        queued=self.row(); queued.csat_delivery_state="Queued"; queued.csat_asked_at=None
        with (patch.object(store,"lock_contact"),
              patch.object(frappe.db,"get_value",return_value=queued),
              patch.object(survey,"transport",return_value=(None,"reply_window_closed")),
              patch.object(survey.service,"settings",return_value={"csat_enabled":1}),
              patch.object(survey,"state") as state,patch.object(frappe,"get_doc") as create):
            survey.deliver("ISSUE")
        state.assert_called_once_with("ISSUE","Skipped","reply_window_closed")
        create.assert_not_called()
