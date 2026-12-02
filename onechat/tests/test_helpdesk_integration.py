from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from onechat.integrations import helpdesk


class TestHelpdeskIntegration(TestCase):
	def test_customer_resolution_uses_explicit_mapping_and_permissions(self):
		rows = [
			SimpleNamespace(doctype="Customer", name="CUST-A"),
			SimpleNamespace(doctype="Customer", name="CUST-B"),
			SimpleNamespace(doctype="Lead", name="LEAD-C"),
		]
		with (
			patch.object(helpdesk.frappe, "get_installed_apps", return_value=["erpnext", "helpdesk"]),
			patch.object(helpdesk.connection, "site") as site,
			patch.object(helpdesk.links, "of", return_value=rows),
			patch.object(helpdesk, "can_read", side_effect=lambda doctype, doc=None: doc != "CUST-B"),
			patch.object(helpdesk.frappe, "get_meta") as meta,
			patch.object(helpdesk.frappe, "get_list", return_value=["HD-A"]) as query,
		):
			site.return_value.is_remote.return_value = False
			meta.return_value.has_field.return_value = True
			self.assertEqual(helpdesk.customer_ids("chat"), ["HD-A"])
			self.assertEqual(query.call_args.kwargs["filters"], {"erpnext_customer": ["in", ["CUST-A"]]})

	def test_remote_erp_not_matched_to_local_helpdesk(self):
		with (
			patch.object(helpdesk.frappe, "get_installed_apps", return_value=["erpnext"]),
			patch.object(helpdesk.connection, "site") as site,
			patch.object(helpdesk.frappe, "get_list") as query,
		):
			site.return_value.is_remote.return_value = True
			self.assertEqual(helpdesk.customer_ids("chat"), [])
			query.assert_not_called()

	def test_ticket_page_is_scoped(self):
		rows = [{"name": str(i)} for i in range(21)]
		with (
			patch.object(helpdesk, "require_app_user"),
			patch.object(helpdesk, "guard"),
			patch.object(helpdesk, "check") as check,
			patch.object(helpdesk.integrations, "find", return_value={"name": "helpdesk"}),
			patch.object(helpdesk, "can_read", return_value=True),
			patch.object(helpdesk, "customer_ids", return_value=["HD-A"]),
			patch.object(helpdesk.frappe, "get_list", return_value=rows) as query,
		):
			result = helpdesk.tickets("chat", 20)
			check.assert_called_once_with("chat")
			self.assertEqual(len(result["rows"]), 20)
			self.assertTrue(result["has_more"])
			self.assertEqual(result["next_start"], 40)
			self.assertEqual(query.call_args.kwargs["filters"], {"customer": ["in", ["HD-A"]]})
			self.assertEqual(query.call_args.kwargs["limit_start"], 20)

	def test_no_customer_never_queries_all_tickets(self):
		with (
			patch.object(helpdesk, "require_app_user"),
			patch.object(helpdesk, "guard"),
			patch.object(helpdesk, "check"),
			patch.object(helpdesk.integrations, "find", return_value={"name": "helpdesk"}),
			patch.object(helpdesk, "can_read", return_value=True),
			patch.object(helpdesk, "customer_ids", return_value=[]),
			patch.object(helpdesk.frappe, "get_list") as query,
		):
			self.assertEqual(helpdesk.tickets("chat")["reason"], "unlinked")
			query.assert_not_called()

	def test_no_ticket_permission_never_queries(self):
		with (
			patch.object(helpdesk, "require_app_user"),
			patch.object(helpdesk, "guard"),
			patch.object(helpdesk, "check"),
			patch.object(helpdesk.integrations, "find", return_value={"name": "helpdesk"}),
			patch.object(helpdesk, "can_read", return_value=False),
			patch.object(helpdesk.frappe, "get_list") as query,
		):
			self.assertEqual(helpdesk.tickets("chat")["reason"], "permission")
			query.assert_not_called()
