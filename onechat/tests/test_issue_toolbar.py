"""Toolbar adapters must not widen access beyond the selected issue."""
from unittest.mock import patch, MagicMock
import frappe
from onechat.tests.compat import UnitTestCase
from onechat.inbox import issue_workspace as api, issue_store as store, issue_security as security
from onechat.calling import outbound_preflight as preflight, outbound_attempts as outbound
from onechat.assistant import api as assistant, access
from onechat.assistant.providers import Turn


class TestIssueToolbar(UnitTestCase):
    def row(self, **kwargs):
        return frappe._dict(dict(name="I", contact="C", whatsapp_account="A", assigned_to="owner",
            status="Open", issue_access_state="Verified", channel="WhatsApp", subject="Support") | kwargs)

    def test_call_scope_only_owner_exact_contact(self):
        with (patch.object(security,"ready",return_value=True),
              patch.object(api.session,"can_read",return_value=True),
              patch.object(store,"read",return_value=self.row()),
              patch.object(preflight,"account_enabled",return_value=True),
              patch.object(preflight,"registered",return_value=True),
              patch.object(preflight,"destination_scope",return_value=("account","number")) as dest):
            self.assertEqual(preflight.issue_scope("I","C",user="owner"),("account","number"))
            dest.assert_called_once_with("A","C")
            for user,contact in (("other","C"),("owner","different")):
                with self.assertRaises(frappe.PermissionError):
                    preflight.issue_scope("I",contact,user=user)
            self.assertEqual(dest.call_count,1)

    def test_call_scope_denies_resolved_issue(self):
        with (patch.object(security,"ready",return_value=True),
              patch.object(api.session,"can_read",return_value=True),
              patch.object(store,"read",return_value=self.row(status="Resolved")),
              patch.object(preflight,"destination_scope") as dest):
            with self.assertRaises(frappe.PermissionError):
                preflight.issue_scope("I","C",user="owner")
            dest.assert_not_called()

    def test_assistant_no_contact_history_or_tools(self):
        row = self.row()
        provider = MagicMock()
        provider.step.return_value=Turn("Summary<draft>Reply</draft>")
        with (patch.object(api,"_context_issue",return_value=("owner",row)),
              patch.object(api.session,"require_read"),
              patch.object(store,"read",return_value=row),
              patch.object(assistant,"settings",return_value={"assistant_enabled":1}),
              patch.object(access,"access",return_value={"read"}),
              patch.object(assistant,"ready",return_value=True),
              patch("onechat.assistant.providers.build",return_value=provider) as build,
              patch.object(assistant,"context") as legacy,
              patch.object(store,"message_rows",return_value=[frappe._dict(type="Incoming",
                  message="This issue only",creation="2026-12-20",content_type="text")]) as recent):
            self.assertEqual(api.assistant_ask("I","Summarise"),{"reply":"Summary","draft":"Reply"})
            recent.assert_called_once_with("I","owner",30)
            legacy.assert_not_called()
            self.assertEqual(build.call_args.args[2],[])
            self.assertIn("This issue only",provider.ask.call_args.args[1])

    def test_assistant_forbidden_issue_does_not_build_provider(self):
        with (patch.object(api,"_context_issue",side_effect=frappe.PermissionError),
              patch("onechat.assistant.providers.build") as build):
            with self.assertRaises(frappe.PermissionError):
                api.assistant_ask("I","Summarise")
            build.assert_not_called()


    def test_issue_attempt_excluded_from_legacy_history(self):
        from onechat.calling import outbound_history
        row = frappe._dict(contact="C", account="A", issue_conversation="I", agent="owner", status="Completed")
        with patch.object(outbound_history.accounts,"can_use",return_value=True):
            self.assertFalse(outbound_history.visible(row,"owner"))

    def test_issue_attempt_controls_require_current_owner(self):
        doc=frappe._dict(issue_conversation="I",contact="C",account="A",phone_id="1",destination="123",status="Prepared")
        with (patch.object(outbound,"enabled",return_value=True),
              patch.object(outbound,"accepted_route",return_value=False),
              patch.object(preflight,"issue_scope",side_effect=frappe.PermissionError) as scope,
              patch.object(preflight,"scope") as legacy):
            with self.assertRaises(frappe.PermissionError):
                outbound.check_scope(doc)
            scope.assert_called_once_with("I","C")
            legacy.assert_not_called()
