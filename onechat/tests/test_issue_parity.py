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
			patch.object(api.session,"can_read",return_value=False),
			patch.object(store,"read",return_value=self.row()),
			patch.object(frappe,"get_all",return_value=[]) as query):
			api.search_messages("I","invoice")
			scope=query.call_args.kwargs["filters"]
			self.assertEqual((scope["issue_conversation"],scope["whatsapp_contact"],scope["whatsapp_account"],scope["issue_route_state"]),("I","C","A","Linked"))



class TestIssueCustomerContext(UnitTestCase):
	def row(self, **values):
		return frappe._dict(dict(name="I", contact="C", whatsapp_account="A",
			assigned_to="owner", issue_access_state="Verified", subject="Support",
			status="Resolved", opened_at="2026-12-01", resolved_at="2026-12-02",
			previous_conversation=None, related_conversation=None) | values)

	def test_history_exact_customer_account_and_owner(self):
		other = self.row(name="Other", assigned_to="someone")
		own = self.row(name="Mine")
		with (patch.object(api,"guard",return_value="owner"),
			patch.object(store,"read",return_value=self.row()),
			patch.object(api.session,"is_admin",return_value=False),
			patch.object(store,"allowed",side_effect=lambda item,user: item.assigned_to == user),
			patch.object(frappe,"get_all",return_value=[other,own]) as query):
			result = api.conversation_history("I")
			self.assertEqual([item["name"] for item in result["rows"]], ["Mine"])
			scope = query.call_args.kwargs["filters"]
			self.assertEqual((scope["contact"],scope["whatsapp_account"],scope["assigned_to"],scope["issue_access_state"]),("C","A","owner","Verified"))
			self.assertNotIn("message", result["rows"][0])

	def test_context_excludes_financial_links_even_for_admin(self):
		from onechat.integrations import links
		items = [frappe._dict(doctype=doctype,name=doctype+"-1") for doctype in
			("Customer","Sales Invoice","Payment Entry","Account","Contact")]
		with (patch.object(api,"guard",return_value="Administrator"),
			patch.object(store,"read",return_value=self.row()),
			patch.object(links,"of",return_value=items),
			patch.object(api.session,"can_read",return_value=True),
			patch.object(api,"_customer_context_page",return_value={"rows":[]})):
			result = api.customer_context("I")
			self.assertEqual([item["doctype"] for item in result["links"]], ["Customer","Contact"])

	def test_tasks_revalidate_project_customer_and_permission(self):
		from onechat.integrations import projects
		with (patch.object(api,"guard",return_value="owner"),
			patch.object(store,"read",return_value=self.row()),
			patch.object(projects,"ready",return_value=True),
			patch.object(api.session,"can_read",return_value=True),
			patch.object(projects,"scoped_project",side_effect=frappe.PermissionError) as scope,
			patch.object(projects,"page") as page):
			with self.assertRaises(frappe.PermissionError):
				api.customer_context_page("I","tasks",project="OTHER_CUSTOMER")
			scope.assert_called_once_with("C","OTHER_CUSTOMER")
			page.assert_not_called()

	def test_tasks_paginate_only_scoped_project(self):
		from onechat.integrations import projects
		with (patch.object(api,"guard",return_value="owner"),
			patch.object(store,"read",return_value=self.row()),
			patch.object(projects,"ready",return_value=True),
			patch.object(api.session,"can_read",return_value=True),
			patch.object(projects,"scoped_project") as scope,
			patch.object(projects,"page",return_value={"rows":[]}) as page):
			api.customer_context_page("I","tasks",20,"P")
			scope.assert_called_once_with("C","P")
			self.assertEqual(page.call_args.args[:2],("Task",{"project":"P"}))
			self.assertEqual(page.call_args.args[3],20)


class TestIssueInsights(UnitTestCase):
	def row(self):
		return frappe._dict(name="I", contact="C", whatsapp_account="A",
			assigned_to="owner", issue_access_state="Verified")

	def test_erp_count_uses_permission_filtered_list_and_full_scope(self):
		with (patch.object(frappe,"get_list",return_value=[
			{"status":"Custom status","count":23},{"status":"Resolved","count":21}]) as query,
			patch.object(frappe,"get_all") as unsafe):
			result = api._status_summary("HD Ticket",{"customer":["in",["C1"]]})
			self.assertEqual(result["total"],44)
			self.assertEqual(result["statuses"][0],{"status":"Custom status","count":23})
			self.assertEqual(query.call_args.kwargs["filters"],{"customer":["in",["C1"]]})
			self.assertEqual(query.call_args.kwargs["limit_page_length"],0)
			self.assertEqual(query.call_args.kwargs["group_by"],"status")
			unsafe.assert_not_called()

	def test_restricted_field_is_not_reported_as_zero(self):
		with patch.object(frappe,"get_list",return_value=[{"count":12}]):
			self.assertIsNone(api._status_summary("HD Ticket",{"customer":"C"}))

	def test_insights_denied_issue_cannot_query_any_records(self):
		with (patch.object(api,"_context_issue",side_effect=frappe.PermissionError),
			patch.object(api,"_status_summary") as summary):
			with self.assertRaises(frappe.PermissionError):
				api.customer_insights("forbidden")
			summary.assert_not_called()

	def test_only_conversation_summary_without_erp_permissions(self):
		with (patch.object(api,"_context_issue",return_value=("owner",self.row())),
			patch.object(api.session,"is_admin",return_value=False),
			patch.object(api,"_customer_context_scope",return_value=(None,None,None,"permission")),
			patch.object(api,"_status_summary",return_value={"total":3,"statuses":[]}) as summary):
			result = api.customer_insights("I")
			self.assertEqual(set(result),{"conversations"})
			summary.assert_called_once_with(store.ISSUE,{"contact":"C","whatsapp_account":"A",
				"issue_access_state":"Verified","assigned_to":"owner"},issue_acl=True)

	def test_task_counts_include_only_readable_customer_projects(self):
		def scope(row,section):
			if section == "tickets": return None,None,None,"unavailable"
			return "Project",{"customer":["in",["C1"]]},[],""
		def allowed(doctype,doc=None,user=None):
			return doctype == "Task" or (doctype == "Project" and doc == "visible-project")
		with (patch.object(api,"_context_issue",return_value=("owner",self.row())),
			patch.object(api.session,"is_admin",return_value=False),
			patch.object(api.session,"can_read",side_effect=allowed),
			patch.object(api,"_customer_context_scope",side_effect=scope),
			patch.object(frappe,"get_list",return_value=["visible-project","denied-project"]) as query,
			patch.object(api,"_status_summary",return_value={"total":4,"statuses":[]}) as summary):
			result = api.customer_insights("I")
			self.assertEqual(set(result),{"conversations","projects","task_access","tasks"})
			summary.assert_any_call("Task",{"project":["in",["visible-project"]]})
			query.assert_called_once_with("Project",filters={"customer":["in",["C1"]]},
				pluck="name",order_by="name asc",limit_page_length=201)

	def test_project_task_insights_reuses_project_permission_scope(self):
		with (patch.object(api,"_context_issue",return_value=("owner",self.row())),
			patch.object(api,"_customer_context_scope",side_effect=frappe.PermissionError) as scope,
			patch.object(api,"_status_summary") as summary):
			with self.assertRaises(frappe.PermissionError):
				api.project_task_insights("I","other-customer")
			scope.assert_called_once_with(self.row(),"tasks","other-customer")
			summary.assert_not_called()

	def test_history_summary_excludes_current_and_other_assignees(self):
		with (patch.object(api,"_context_issue",return_value=("owner",self.row())),
			patch.object(api.session,"is_admin",return_value=False),
			patch.object(api,"_status_summary",return_value={"total":2}) as summary):
			api.conversation_insights("I")
			summary.assert_called_once_with(store.ISSUE,{"contact":"C","whatsapp_account":"A",
				"issue_access_state":"Verified","assigned_to":"owner","name":["!=","I"]},issue_acl=True)
