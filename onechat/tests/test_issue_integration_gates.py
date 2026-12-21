from datetime import datetime
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

import frappe

from onechat.inbox import issue_ingress, issue_security, issue_workspace
from onechat.whatsapp import message as whatsapp_message
from onechat.tests.compat import UnitTestCase


class TestIssueLegacyWriterGate(UnitTestCase):
	def test_legacy_file_permission_does_not_deny_default_access(self):
		with patch.object(issue_security, "file_scope", return_value=None):
			self.assertTrue(issue_security.file_permission(frappe._dict(), "read", "agent@example.invalid"))

	def test_scoped_file_permission_returns_explicit_decision(self):
		doc = frappe._dict()
		with patch.object(issue_security, "file_scope", return_value=False):
			self.assertFalse(issue_security.file_permission(doc, "read", "agent@example.invalid"))
		with patch.object(issue_security, "file_scope", return_value=True):
			self.assertTrue(issue_security.file_permission(doc, "read", "agent@example.invalid"))

	def test_legacy_outgoing_message_is_denied_for_managed_contact(self):
		doc = frappe._dict(
			{
				"type": "Outgoing",
				"whatsapp_contact": "WC-ISSUE-1",
				"flags": frappe._dict(),
			}
		)
		with patch.object(issue_security, "managed_for", return_value=True):
			with self.assertRaises(frappe.PermissionError):
				issue_security.prevent_legacy_write(doc)

	def test_consent_control_message_remains_allowed(self):
		doc = frappe._dict({"type": "Outgoing", "flags": frappe._dict(consent_message=True)})
		with patch.object(issue_security, "managed_for") as managed:
			issue_security.prevent_legacy_write(doc)
		managed.assert_not_called()

	def test_incoming_messages_are_not_blocked_by_outgoing_gate(self):
		doc = frappe._dict({"type": "Incoming", "flags": frappe._dict()})
		with patch.object(issue_security, "managed_for") as managed:
			issue_security.prevent_legacy_write(doc)
		managed.assert_not_called()

	def test_issue_flow_writer_can_send_only_to_its_verified_issue(self):
		doc = frappe._dict(
			{
				"type": "Outgoing",
				"whatsapp_contact": "CONTACT-1",
				"whatsapp_account": "ACCOUNT-1",
				"issue_conversation": "ISSUE-1",
				"issue_route_state": "Linked",
				"flags": frappe._dict(onechat_issue_writer=True),
			}
		)
		issue = frappe._dict(
			contact="CONTACT-1",
			whatsapp_account="ACCOUNT-1",
			issue_access_state="Verified",
			status="Open",
		)
		with (
			patch.object(issue_security, "managed_for", return_value=True),
			patch.object(frappe.db, "get_value", return_value=issue),
		):
			issue_security.prevent_legacy_write(doc)

	def test_managed_contact_resolution_is_cached_per_message(self):
		doc = frappe._dict({"whatsapp_contact": "WC-ISSUE-1", "flags": frappe._dict()})
		with patch.object(issue_security, "managed", return_value=True) as managed:
			self.assertTrue(issue_security.managed_for(doc))
			self.assertTrue(issue_security.managed_for(doc))
		managed.assert_called_once_with("WC-ISSUE-1")

	def test_unresolved_contact_is_not_cached_as_legacy(self):
		doc = frappe._dict({"flags": frappe._dict()})
		with patch.object(issue_security, "managed", return_value=True) as managed:
			self.assertFalse(issue_security.managed_for(doc))
			doc.whatsapp_contact = "WC-ISSUE-2"
			self.assertTrue(issue_security.managed_for(doc))
		managed.assert_called_once_with("WC-ISSUE-2")


class TestScopedAttachmentUpload(UnitTestCase):
	def upload_request(self, *, doctype=None, docname=None):
		file_obj = SimpleNamespace(filename="private.txt", stream=BytesIO(b"customer data"))
		request = frappe._dict(files={"file": file_obj})
		form = frappe._dict(doctype=doctype, docname=docname)
		return request, form

	def test_uploads_are_always_private_even_if_client_requests_public(self):
		request, form = self.upload_request(doctype="OneChat Conversation", docname="ISSUE-1")
		saved = frappe._dict(file_url="/private/files/private.txt", file_name="private.txt", file_size=13, name="FILE-1", file_type="text/plain")
		with (
			patch.object(frappe, "request", request),
			patch.object(frappe, "form_dict", form),
			patch.object(whatsapp_message, "require_app_user"),
			patch.object(whatsapp_message, "require"),
			patch.object(whatsapp_message, "save_file", return_value=saved) as save,
			patch("onechat.inbox.issue_store.read", return_value=frappe._dict(contact="C", whatsapp_account="A", assigned_to=frappe.session.user, issue_access_state="Verified", status="Open")) as read,
			patch("onechat.inbox.issue_store.lock_contact"),
		):
			whatsapp_message.upload_whatsapp_attachment()
		read.assert_any_call("ISSUE-1", frappe.session.user)
		read.assert_any_call("ISSUE-1", frappe.session.user, lock=True)
		self.assertIs(save.call_args.kwargs["is_private"], True)

	def test_upload_rejects_unrelated_doctypes(self):
		request, form = self.upload_request(doctype="Customer", docname="CUST-1")
		with (
			patch.object(frappe, "request", request),
			patch.object(frappe, "form_dict", form),
			patch.object(whatsapp_message, "require_app_user"),
			patch.object(whatsapp_message, "require"),
			patch.object(whatsapp_message, "save_file") as save,
		):
			with self.assertRaises(frappe.PermissionError):
				whatsapp_message.upload_whatsapp_attachment()
		save.assert_not_called()

	def test_scoped_file_hook_forces_private_storage(self):
		doc = frappe._dict(attached_to_doctype="OneChat Message", attached_to_name="MSG-1", is_private=0)
		with patch.object(issue_security, "scoped_reference", return_value=True):
			issue_security.force_private_scoped_file(doc)
		self.assertEqual(doc.is_private, 1)

	def test_legacy_file_hook_leaves_existing_storage_policy_unchanged(self):
		doc = frappe._dict(attached_to_doctype="Customer", attached_to_name="CUST-1", is_private=0)
		with patch.object(issue_security, "scoped_reference", return_value=False):
			issue_security.force_private_scoped_file(doc)
		self.assertEqual(doc.is_private, 0)


class TestIssueWorkspaceSend(UnitTestCase):
	def test_supervisor_read_access_does_not_allow_send_for_unassigned_issue(self):
		row = frappe._dict(name="ISSUE-1", assigned_to="other@example.invalid", issue_access_state="Verified", status="Open")
		with (
			patch.object(issue_workspace, "guard", return_value="agent@example.invalid"),
			patch.object(issue_workspace.store, "read", return_value=row),
			patch.object(issue_workspace.store, "deny", side_effect=frappe.PermissionError),
		):
			with self.assertRaises(frappe.PermissionError):
				issue_workspace._send_guard("ISSUE-1")

	def test_resolved_issue_cannot_be_used_for_send(self):
		row = frappe._dict(name="ISSUE-1", assigned_to="agent@example.invalid", issue_access_state="Verified", status="Resolved")
		with (
			patch.object(issue_workspace, "guard", return_value="agent@example.invalid"),
			patch.object(issue_workspace.store, "read", return_value=row),
			patch.object(issue_workspace.store, "deny", side_effect=frappe.PermissionError),
		):
			with self.assertRaises(frappe.PermissionError):
				issue_workspace._send_guard("ISSUE-1")

	def test_send_rejects_unsupported_content_type(self):
		row = frappe._dict(name="ISSUE-1")
		with (
			patch.object(issue_workspace, "_send_guard", return_value=("agent@example.invalid", row)),
			patch.object(issue_workspace.store, "deny", side_effect=frappe.PermissionError),
			patch.object(issue_workspace, "_outgoing") as outgoing,
		):
			with self.assertRaises(frappe.PermissionError):
				issue_workspace.send("ISSUE-1", "hello", content_type="interactive")
			outgoing.assert_not_called()

	def test_send_template_rejects_blank_template(self):
		row = frappe._dict(name="ISSUE-1")
		with (
			patch.object(issue_workspace, "_send_guard", return_value=("agent@example.invalid", row)),
			patch.object(issue_workspace.store, "deny", side_effect=frappe.PermissionError),
			patch.object(issue_workspace, "_outgoing") as outgoing,
		):
			with self.assertRaises(frappe.PermissionError):
				issue_workspace.send_template("ISSUE-1", "   ")
			outgoing.assert_not_called()

class TestIssueWorkspaceReplyIsolation(UnitTestCase):
    def test_quote_from_another_issue_is_denied(self):
        row = frappe._dict(name="ISSUE-1", contact="CONTACT-1", whatsapp_account="ACCOUNT-1")
        contact = frappe._dict(mobile_no="15551234567", disable=0)
        quoted = frappe._dict(
            name="MSG-2", message_id="wamid.2", issue_conversation="ISSUE-2",
            issue_route_state="Linked", whatsapp_contact="CONTACT-1", whatsapp_account="ACCOUNT-1"
        )
        with (
            patch("onechat.inbox.accounts.can_use", return_value=True),
            patch("onechat.inbox.contact_accounts.rows_of", return_value=[frappe._dict(account="ACCOUNT-1")]),
            patch("onechat.inbox.contact_accounts.window_open", return_value=True),
            patch.object(frappe.db, "get_value", side_effect=["WhatsApp", contact, quoted]),
            patch.object(issue_workspace.store, "deny", side_effect=frappe.PermissionError),
            patch.object(frappe, "new_doc") as new_doc,
        ):
            with self.assertRaises(frappe.PermissionError):
                issue_workspace._outgoing(row, message="reply", reply_to="MSG-2")
        new_doc.assert_not_called()


class TestIssueInboundIntegration(UnitTestCase):
    def setUp(self):
        self.doc = frappe._dict(
            name="MSG-IN-1", type="Incoming", content_type="text", message="Need help",
            whatsapp_contact="CONTACT-1", whatsapp_account="ACCOUNT-1", creation="2026-12-16 10:00:00",
            reference_doctype="OneChat Contact", reference_name="CONTACT-1", flags=frappe._dict()
        )

    def test_disabled_issue_inbox_leaves_unmanaged_contacts_on_legacy_path(self):
        with (
            patch.object(frappe.db, "exists", return_value=True),
            patch.object(frappe.db, "get_value", side_effect=["WhatsApp", frappe._dict(whatsapp_account="ACCOUNT-1", team="TEAM-1")]),
            patch.object(frappe, "get_meta", return_value=frappe._dict(has_field=lambda field: field == "issue_inbox_enabled")),
            patch.object(issue_security, "ready", return_value=True),
            patch.object(issue_security, "managed", return_value=False),
            patch.object(frappe.db, "get_single_value", return_value=0),
            patch.object(issue_ingress, "route") as route,
            patch("onechat.inbox.contact_accounts.touch") as touch,
        ):
            issue_ingress.on_message(self.doc)
        route.assert_not_called()
        touch.assert_not_called()

    def test_inbound_contact_is_resolved_before_routing(self):
        self.doc.whatsapp_contact = None
        self.doc.reference_doctype = None
        self.doc.reference_name = None
        with (
            patch.object(frappe.db, "exists", return_value=True),
            patch.object(frappe.db, "get_value", side_effect=["WhatsApp", frappe._dict(whatsapp_account="ACCOUNT-1", team="TEAM-1")]),
            patch.object(frappe, "get_meta", return_value=frappe._dict(has_field=lambda field: field == "issue_inbox_enabled")),
            patch.object(issue_security, "ready", return_value=True),
            patch.object(issue_security, "managed", return_value=False),
            patch.object(frappe.db, "get_single_value", return_value=0),
            patch("onechat.inbox.conversations.ensure_contact", return_value="CONTACT-1") as ensure,
            patch.object(frappe.db, "set_value") as set_value,
            patch.object(issue_ingress, "route") as route,
        ):
            issue_ingress.on_message(self.doc)
        ensure.assert_called_once_with(self.doc)
        self.assertEqual(self.doc.whatsapp_contact, "CONTACT-1")
        self.assertEqual(self.doc.reference_name, "CONTACT-1")
        set_value.assert_called_once_with(
            "OneChat Message", "MSG-IN-1",
            {"whatsapp_contact": "CONTACT-1", "reference_doctype": "OneChat Contact", "reference_name": "CONTACT-1"},
            update_modified=False,
        )
        route.assert_not_called()

    def test_enabled_issue_inbox_routes_first_inbound_message(self):
        settings_meta = frappe._dict(has_field=lambda field: field == "issue_inbox_enabled")
        with (
            patch.object(frappe.db, "exists", return_value=True),
            patch.object(frappe, "get_meta", return_value=settings_meta),
            patch.object(frappe.db, "get_value", side_effect=["WhatsApp", frappe._dict(whatsapp_account="ACCOUNT-1", team="TEAM-1"), "agent@example.invalid"]),
            patch.object(issue_security, "ready", return_value=True),
            patch.object(issue_security, "managed", return_value=False),
            patch.object(frappe.db, "get_single_value", return_value=1),
            patch.object(issue_ingress, "route", return_value={"action": "route", "issue": "ISSUE-1"}) as route,
            patch("onechat.inbox.contact_accounts.touch") as touch,
            patch.object(issue_ingress.issue_events, "publish") as publish,
        ):
            issue_ingress.on_message(self.doc)
        route.assert_called_once_with("MSG-IN-1", "CONTACT-1", "ACCOUNT-1")
        self.assertEqual(self.doc.issue_conversation, "ISSUE-1")
        self.assertEqual(self.doc.issue_route_state, "Linked")
        self.assertTrue(self.doc.flags.onechat_managed_contact_checked)
        self.assertTrue(self.doc.flags.onechat_managed_contact)
        touch.assert_called_once()
        publish.assert_called_once_with("ISSUE-1")

    def test_customer_choice_runs_original_message_not_control_token(self):
        pending = frappe._dict(name="PENDING-MSG")
        with (
            patch.object(frappe.db, "exists", return_value=True),
            patch.object(frappe, "get_meta", return_value=frappe._dict(has_field=lambda _: True)),
            patch.object(frappe.db, "get_value", side_effect=["WhatsApp", frappe._dict(whatsapp_account="ACCOUNT-1", team="TEAM-1"), "agent@example.invalid"]),
            patch.object(issue_security, "ready", return_value=True),
            patch.object(issue_security, "managed", return_value=True),
            patch.object(frappe.db, "get_single_value", return_value=1),
            patch.object(issue_ingress, "route", return_value={"action": "route", "issue": "ISSUE-1", "reason": "customer_choice", "pending_message": "PENDING-MSG"}),
            patch("onechat.inbox.contact_accounts.touch"),
            patch.object(frappe, "get_doc", return_value=pending),
            patch("onechat.automation.engine.on_message") as flow,
            patch.object(issue_ingress.issue_events, "publish"),
        ):
            issue_ingress.on_message(self.doc)
        self.assertEqual(self.doc.issue_route_state, "Control")
        self.assertFalse(self.doc.get("issue_conversation"))
        flow.assert_called_once_with(pending)

    def test_selector_menu_is_queued_after_commit(self):
        menu = {"type": "list", "options": [{"id": "oci_example"}]}
        with (
            patch.object(frappe.db, "exists", return_value=True),
            patch.object(frappe.db, "get_value", side_effect=["WhatsApp", frappe._dict(whatsapp_account="ACCOUNT-1", team="TEAM-1")]),
            patch.object(frappe, "get_meta", return_value=frappe._dict(has_field=lambda field: field == "issue_inbox_enabled")),
            patch.object(issue_security, "ready", return_value=True),
            patch.object(issue_security, "managed", return_value=True),
            patch.object(frappe.db, "get_single_value", return_value=0),
            patch.object(issue_ingress, "route", return_value={"action": "menu", "pending_message": "MSG-IN-1", "menu": menu}),
            patch("onechat.inbox.contact_accounts.touch"),
            patch.object(frappe, "enqueue") as enqueue,
        ):
            issue_ingress.on_message(self.doc)
        enqueue.assert_called_once_with(
            "onechat.inbox.issue_delivery.send_selector", contact="CONTACT-1", account="ACCOUNT-1",
            pending_message="MSG-IN-1", menu=menu, queue="short", enqueue_after_commit=True, timeout=60
        )

    def test_consent_keyword_does_not_create_issue(self):
        self.doc.message = "STOP"
        with (
            patch.object(frappe.db, "exists", return_value=True),
            patch.object(frappe.db, "get_value", side_effect=["WhatsApp", frappe._dict(whatsapp_account="ACCOUNT-1", team="TEAM-1")]),
            patch.object(frappe, "get_meta", return_value=frappe._dict(has_field=lambda field: field == "issue_inbox_enabled")),
            patch.object(issue_security, "ready", return_value=True),
            patch.object(issue_security, "managed", return_value=True),
            patch.object(frappe.db, "get_single_value", return_value=1),
            patch.object(frappe.db, "set_value") as set_value,
            patch.object(issue_ingress, "route") as route,
            patch("onechat.inbox.contact_accounts.touch") as touch,
        ):
            issue_ingress.on_message(self.doc)
        route.assert_not_called()
        set_value.assert_called_once_with("OneChat Message", "MSG-IN-1", "issue_route_state", "Control", update_modified=False)
        touch.assert_called_once()

    def test_routing_error_keeps_message_in_private_review_state(self):
        with (
            patch.object(frappe.db, "exists", return_value=True),
            patch.object(frappe.db, "get_value", side_effect=["WhatsApp", frappe._dict(whatsapp_account="ACCOUNT-1", team="TEAM-1")]),
            patch.object(frappe, "get_meta", return_value=frappe._dict(has_field=lambda field: field == "issue_inbox_enabled")),
            patch.object(issue_security, "ready", return_value=True),
            patch.object(issue_security, "managed", return_value=True),
            patch.object(frappe.db, "get_single_value", return_value=0),
            patch.object(issue_ingress, "route", side_effect=RuntimeError("test")),
            patch.object(frappe.db, "set_value") as set_value,
            patch.object(frappe, "log_error") as log_error,
            patch("onechat.inbox.contact_accounts.touch"),
        ):
            issue_ingress.on_message(self.doc)
        set_value.assert_called_once_with("OneChat Message", "MSG-IN-1", "issue_route_state", "Review", update_modified=False)
        log_error.assert_called_once_with(title="OneChat issue routing")

    def test_singleton_feature_flag_uses_meta_field_lookup(self):
        with (
            patch.object(frappe.db, "exists", return_value=True),
            patch.object(frappe.db, "get_value", side_effect=["WhatsApp", frappe._dict(whatsapp_account="ACCOUNT-1", team="TEAM-1")]),
            patch.object(frappe, "get_meta", return_value=frappe._dict(has_field=lambda field: False)) as get_meta,
            patch.object(frappe.db, "has_column") as has_column,
            patch.object(issue_security, "ready", return_value=True),
            patch.object(issue_security, "managed", return_value=False),
        ):
            issue_ingress.on_message(self.doc)
        get_meta.assert_called_once_with("OneChat Settings")
        has_column.assert_not_called()

    def test_outgoing_messages_are_not_routed_by_inbound_hook(self):
        self.doc.type = "Outgoing"
        with patch.object(issue_ingress, "route") as route:
            issue_ingress.on_message(self.doc)
        route.assert_not_called()


class TestIssueControlWriterGate(UnitTestCase):
    def test_control_message_must_reference_matching_pending_review_message(self):
        doc = frappe._dict(
            type="Outgoing", content_type="interactive", issue_route_state="Control",
            whatsapp_contact="CONTACT-1", whatsapp_account="ACCOUNT-1",
            reference_doctype="OneChat Message", reference_name="MSG-1", buttons='{"type":"list","options":[{"id":"oci_valid"}]}',
            to="15551234567"
        )
        wrong_pending = frappe._dict(
            type="Incoming", whatsapp_contact="OTHER-CONTACT", whatsapp_account="ACCOUNT-1",
            issue_conversation=None, issue_route_state="Review"
        )
        with (
            patch.object(issue_security, "managed", return_value=True),
            patch.object(frappe.db, "get_value", return_value=wrong_pending),
            patch.object(issue_security.store, "deny", side_effect=frappe.PermissionError),
            patch.object(frappe, "get_all") as get_all,
        ):
            with self.assertRaises(frappe.PermissionError):
                issue_security.validate_control_message(doc)
        get_all.assert_not_called()

class TestIssueAssignment(UnitTestCase):
    def test_auto_assignment_off_leaves_issue_unassigned(self):
        from onechat.inbox import issue_assignment
        with patch("onechat.inbox.routing.config", return_value=frappe._dict(auto_assign=0)):
            self.assertEqual(issue_assignment.pick("CONTACT-1", "ACCOUNT-1"), (None, None))

    def test_issue_assignment_filters_agents_without_account_access(self):
        from onechat.inbox import issue_assignment
        agent = frappe._dict(user="agent@example.invalid", name="AGENT-1")
        with (
            patch("onechat.inbox.routing.config", return_value=frappe._dict(auto_assign=1, assign_team=None, assign_capacity=0, assign_sticky=0)),
            patch("onechat.inbox.accounts.teams_for", return_value=set()),
            patch.object(frappe.db, "get_value", return_value=frappe._dict(team=None)),
            patch("onechat.inbox.routing.eligible_agents", return_value=[agent]),
            patch("onechat.inbox.issue_store.enabled_agent", return_value=True),
            patch("onechat.inbox.issue_store.account_allowed", return_value=False),
        ):
            self.assertEqual(issue_assignment.pick("CONTACT-1", "ACCOUNT-1"), (None, None))

    def test_issue_assignment_returns_none_when_no_agent_is_eligible(self):
        from onechat.inbox import issue_assignment
        with (
            patch("onechat.inbox.routing.config", return_value=frappe._dict(auto_assign=1, assign_team=None)),
            patch("onechat.inbox.accounts.teams_for", return_value=set()),
            patch.object(frappe.db, "get_value", return_value=frappe._dict(team=None)),
            patch("onechat.inbox.routing.eligible_agents", return_value=[]),
        ):
            self.assertEqual(issue_assignment.pick("CONTACT-1", "ACCOUNT-1"), (None, None))

    def test_non_owner_cannot_reassign_issue(self):
        row = frappe._dict(name="ISSUE-1", assigned_to="other@example.invalid", team="TEAM-1")
        with (
            patch.object(issue_workspace, "guard", return_value="agent@example.invalid"),
            patch.object(issue_workspace.store, "read", return_value=row),
            patch.object(issue_workspace.session, "is_admin", return_value=False),
            patch.object(issue_workspace.store, "deny", side_effect=frappe.PermissionError),
            patch.object(issue_workspace.store, "set_owner") as set_owner,
        ):
            with self.assertRaises(frappe.PermissionError):
                issue_workspace.assign("ISSUE-1", "new-agent@example.invalid")
        set_owner.assert_not_called()


class TestIssueAccountIsolation(UnitTestCase):
    def test_contact_can_have_issue_threads_on_multiple_whatsapp_accounts(self):
        from onechat.inbox import issue_store
        contact = frappe._dict(name="CONTACT-1", disable=0, channel="WhatsApp", whatsapp_account="ACCOUNT-2")
        with (
            patch.object(frappe.db, "get_value", return_value=contact),
            patch.object(frappe.db, "exists", return_value="CONTACT-ACCOUNT-1"),
        ):
            row = issue_store.lock_contact("CONTACT-1", "ACCOUNT-1")
        self.assertEqual(row.name, "CONTACT-1")

    def test_unlinked_account_cannot_access_contact_issue(self):
        from onechat.inbox import issue_store
        contact = frappe._dict(name="CONTACT-1", disable=0, channel="WhatsApp", whatsapp_account="ACCOUNT-2")
        with (
            patch.object(frappe.db, "get_value", return_value=contact),
            patch.object(frappe.db, "exists", return_value=None),
            patch.object(issue_store, "deny", side_effect=frappe.PermissionError),
        ):
            with self.assertRaises(frappe.PermissionError):
                issue_store.lock_contact("CONTACT-1", "ACCOUNT-1")

class TestIssueSelectorDelivery(UnitTestCase):
    def test_selector_is_not_sent_after_the_whatsapp_window_closes(self):
        from onechat.inbox import issue_delivery, issue_selector
        token = "oci_" + "a" * 48
        choice = frappe._dict(
            record_key=issue_selector.digest(token), contact="CONTACT-1", account="ACCOUNT-1",
            pending_message="MSG-1", state="Pending", expires_at="2026-12-16 23:59:00"
        )
        pending = frappe._dict(
            type="Incoming", whatsapp_contact="CONTACT-1", whatsapp_account="ACCOUNT-1",
            issue_conversation=None, issue_route_state="Review"
        )
        menu = {"type": "list", "options": [{"id": token, "title": "Conversation"}]}
        with (
            patch("onechat.inbox.issue_store.lock_contact"),
            patch.object(frappe.db, "get_value", return_value=pending),
            patch.object(frappe, "get_all", return_value=[choice]),
            patch("onechat.inbox.contact_accounts.rows_of", return_value=[frappe._dict(account="ACCOUNT-1")]),
            patch("onechat.inbox.contact_accounts.window_open", return_value=False),
            patch("frappe.utils.now_datetime", return_value=datetime(2026, 12, 16, 12, 0)),
            patch.object(frappe, "get_doc") as get_doc,
        ):
            issue_delivery.send_selector("CONTACT-1", "ACCOUNT-1", "MSG-1", menu)
        get_doc.assert_not_called()

class TestIssueSelectorControlAuthorization(UnitTestCase):
    def test_valid_selector_control_message_is_authorized(self):
        import json
        from onechat.inbox import issue_selector
        token = "oci_" + "a" * 48
        doc = frappe._dict(
            type="Outgoing", content_type="interactive", issue_route_state="Control",
            whatsapp_contact="CONTACT-1", whatsapp_account="ACCOUNT-1",
            reference_doctype="OneChat Message", reference_name="MSG-1",
            buttons=json.dumps({"type": "list", "options": [{"id": token, "title": "Issue"}]}),
            to="15551234567", flags=frappe._dict(onechat_issue_control_writer=True)
        )
        pending = frappe._dict(
            type="Incoming", whatsapp_contact="CONTACT-1", whatsapp_account="ACCOUNT-1",
            issue_conversation=None, issue_route_state="Review"
        )
        choices = [frappe._dict(
            record_key=issue_selector.digest(token), contact="CONTACT-1", account="ACCOUNT-1",
            pending_message="MSG-1", state="Pending", expires_at="2026-12-16 23:59:00"
        )]
        with (
            patch.object(issue_security, "managed", return_value=True),
            patch.object(frappe.db, "get_value", side_effect=[pending, frappe._dict(status="Active", channel="WhatsApp"), frappe._dict(mobile_no="15551234567", disable=0)]),
            patch.object(frappe, "get_all", return_value=choices),
            patch("onechat.inbox.contact_accounts.rows_of", return_value=[frappe._dict(account="ACCOUNT-1")]),
            patch("onechat.inbox.contact_accounts.window_open", return_value=True),
            patch("frappe.utils.now_datetime", return_value=datetime(2026, 12, 16, 12, 0)),
        ):
            issue_security.prevent_legacy_write(doc)

    def test_selector_delivery_creates_only_a_control_message(self):
        from onechat.inbox import issue_delivery, issue_selector
        token = "oci_" + "b" * 48
        choice = frappe._dict(
            record_key=issue_selector.digest(token), contact="CONTACT-1", account="ACCOUNT-1",
            pending_message="MSG-1", state="Pending", expires_at="2026-12-16 23:59:00"
        )
        pending = frappe._dict(
            type="Incoming", whatsapp_contact="CONTACT-1", whatsapp_account="ACCOUNT-1",
            issue_conversation=None, issue_route_state="Review"
        )
        menu = {"type": "list", "options": [{"id": token, "title": "Conversation"}]}
        outgoing = frappe._dict(flags=frappe._dict(), status="Success", message_id="wamid.out", insert=__import__("unittest.mock").mock.Mock())
        with (
            patch("onechat.inbox.issue_store.lock_contact"),
            patch.object(frappe.db, "get_value", side_effect=[pending, frappe._dict(status="Active", channel="WhatsApp"), frappe._dict(mobile_no="15551234567", disable=0)]),
            patch.object(frappe, "get_all", return_value=[choice]),
            patch("onechat.inbox.contact_accounts.rows_of", return_value=[frappe._dict(account="ACCOUNT-1")]),
            patch("onechat.inbox.contact_accounts.window_open", return_value=True),
            patch.object(issue_security, "managed", return_value=True),
            patch("frappe.utils.now_datetime", return_value=datetime(2026, 12, 16, 12, 0)),
            patch.object(frappe, "get_doc", return_value=outgoing) as get_doc,
        ):
            issue_delivery.send_selector("CONTACT-1", "ACCOUNT-1", "MSG-1", menu)
        self.assertTrue(outgoing.flags.onechat_issue_control_writer)
        outgoing.insert.assert_called_once_with(ignore_permissions=True)
        payload = get_doc.call_args.args[0]
        self.assertEqual(payload["issue_route_state"], "Control")
        self.assertEqual(payload["reference_name"], "MSG-1")
        self.assertNotIn("issue_conversation", payload)


class TestFreshGreetingChoice(UnitTestCase):
	def test_one_open_issue_greeting_offers_choice_but_normal_message_routes(self):
		from onechat.inbox.issue_policy import Issue, decide

		issue = Issue("ISSUE-1", "C", "A", datetime(2026, 12, 17))
		self.assertEqual(decide("C", "A", [issue], choose_existing=True).action, "select")
		self.assertEqual(decide("C", "A", [issue]).issue, "ISSUE-1")
		self.assertEqual(decide("C", "A", [], choose_existing=True).action, "create")
		self.assertEqual(decide("C", "A", [issue], reply="ISSUE-1", choose_existing=True).issue, "ISSUE-1")
		self.assertEqual(decide("C", "A", [issue], explicit="ISSUE-1", choose_existing=True).issue, "ISSUE-1")
