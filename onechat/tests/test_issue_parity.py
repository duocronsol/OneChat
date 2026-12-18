"""Issue view verification: exact routing, unread and authorized action contract."""
from unittest.mock import patch
import frappe
from onechat.inbox import issue_workspace as api, issue_store as store, conversation_actions as actions
from onechat.tests.compat import UnitTestCase


class TestIssueReadParity(UnitTestCase):
	def row(self):
		return frappe._dict(name="I", contact="C", whatsapp_account="A",
			assigned_to="owner", issue_access_state="Verified", issue_unread_count=4, status="Open")

	def check(self, user, supervisor, explicit, latest, expect):
		row = self.row()
		with (patch.object(api, "guard", return_value=user),
			patch.object(api.session, "require_read"),
			patch.object(store, "read", return_value=row),
			patch.object(store, "lock_contact"),
			patch.object(store, "allowed", side_effect=lambda r,u,alert=False: u == "owner" or (supervisor and not alert)),
			patch.object(api.session, "is_admin", return_value=supervisor),
			patch.object(frappe.db,"get_value",return_value="newest") as lookup,
			patch.object(frappe.db,"set_value") as write,
			patch.object(frappe,"publish_realtime") as event):
			self.assertEqual(api.mark_read("I", latest, supervisor_confirm=explicit),expect)
			if expect:
				write.assert_called_once_with(store.ISSUE,"I","issue_unread_count",0,update_modified=False)
				self.assertEqual(lookup.call_args.args[1], {"issue_conversation":"I","whatsapp_contact":"C","whatsapp_account":"A","issue_route_state":"Linked"})
				self.assertEqual({call.kwargs["user"] for call in event.call_args_list},{user,"owner"})
			else:
				write.assert_not_called()
				event.assert_not_called()

	def test_owner_reads_latest(self): self.check("owner", False, 0, "newest", True)
	def test_owner_cannot_clear_new_arrival(self): self.check("owner", False, 0, "old", False)
	def test_supervisor_preview_preserves_unread(self): self.check("admin", True, 0, "newest", False)
	def test_supervisor_explicit_clear(self): self.check("admin", True, 1, "newest", True)
	def test_other_agent_cannot_confirm(self): self.check("other", False, 1, "newest", False)

	def test_supervisor_action_cannot_mutate(self):
		row = self.row()
		with (patch.object(api,"guard",return_value="admin"),
			patch.object(store,"read",return_value=row),
			patch.object(api,"_send_guard",side_effect=frappe.PermissionError) as owner):
			self.assertEqual(actions.issue_scope("I","view_ticket_status"),(row,False))
			owner.assert_not_called()
			with self.assertRaises(frappe.PermissionError):
				actions.issue_scope("I","add_internal_note")

	def test_search_scopes_exact_issue(self):
		with (patch.object(api,"guard",return_value="owner"),
			patch.object(api.session,"require_read"),
			patch.object(store,"read",return_value=self.row()),
			patch.object(frappe,"get_all",return_value=[]) as query):
			api.search_messages("I","invoice")
			scope=query.call_args.kwargs["filters"]
			self.assertEqual((scope["issue_conversation"],scope["whatsapp_contact"],scope["whatsapp_account"],scope["issue_route_state"]),("I","C","A","Linked"))
