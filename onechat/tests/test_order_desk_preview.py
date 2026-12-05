from unittest import TestCase
from unittest.mock import Mock, patch

import frappe
from onechat.integrations import order_desk_preview as preview

APPS = ["onechat", "helpdesk", "erpnext", "order_desk"]


class TestOrderDeskPreview(TestCase):
	def test_ready_requires_all_apps_and_explicit_valid_scope(self):
		with patch.object(preview.frappe, "get_installed_apps", return_value=APPS) as apps:
			for scope in (None, "SECO", [], [" SECO"], ["SECO", 3], ["SECO"] * 51):
				with patch.object(preview.frappe, "conf", {"order_desk_onechat_companies": scope}):
					self.assertFalse(preview.ready())
			with patch.object(preview.frappe, "conf", {"order_desk_onechat_companies": ["SECO"]}):
				self.assertTrue(preview.ready())
				apps.return_value = APPS[:-1]
				self.assertFalse(preview.ready())

	def test_off_or_no_application_access_never_loads_adapter(self):
		with (
			patch.object(preview, "require_app_user") as check,
			patch.object(preview.integrations, "find", return_value=None) as find,
			patch.object(preview.frappe, "get_attr") as load,
			patch.object(preview, "_", side_effect=lambda s: s),
			patch.object(preview.frappe, "throw", side_effect=frappe.PermissionError),
		):
			with self.assertRaises(frappe.PermissionError):
				preview.cases("fixture")
			find.assert_called_once_with(preview.NAME)
			load.assert_not_called()
			find.reset_mock()
			check.side_effect = frappe.PermissionError
			with self.assertRaises(frappe.PermissionError):
				preview.cases("fixture")
			find.assert_not_called()
			load.assert_not_called()

	def test_passes_only_contact_and_cursor_and_does_not_retry_denial(self):
		result = {"rows": [{"reference": "3", "stage": "Review"}], "next_after": None}
		adapter = Mock(return_value=result)
		with (
			patch.object(preview, "require_app_user"),
			patch.object(preview.integrations, "find", return_value={"name": preview.NAME}),
			patch.object(preview.frappe, "get_attr", return_value=adapter) as load,
		):
			self.assertEqual(preview.cases("fixture", "1"), result)
			load.assert_called_once_with("order_desk.onechat_context.conversation_orders")
			adapter.assert_called_once_with("fixture", "1")
			adapter.side_effect = frappe.PermissionError
			with self.assertRaises(frappe.PermissionError):
				preview.cases("other", "1")
			self.assertEqual(adapter.call_count, 2)
