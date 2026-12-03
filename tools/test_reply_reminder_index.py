import pathlib
import sys
import types
import unittest
from unittest.mock import MagicMock, patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
frappe=types.ModuleType("frappe")
frappe.db=MagicMock()
with patch.dict(sys.modules,{"frappe":frappe}):
    from onechat.patches import add_reply_reminder_index as index

class TestReplyIndex(unittest.TestCase):
    def setUp(self):
        frappe.db.reset_mock()
        frappe.db.table_exists.return_value=True
        frappe.db.has_column.return_value=True
        frappe.db.has_column.side_effect=None

    def test_composite_index(self):
        self.assertTrue(index.execute())
        frappe.db.add_index.assert_called_once_with("OneChat Message",
            ["whatsapp_contact","whatsapp_account","type","creation"],
            index_name="onechat_contact_account_type_creation")

    def test_missing_table(self):
        frappe.db.table_exists.return_value=False
        self.assertFalse(index.execute())
        frappe.db.add_index.assert_not_called()

    def test_incomplete_schema(self):
        frappe.db.has_column.side_effect=lambda table,field:field!="whatsapp_account"
        self.assertFalse(index.execute())
        frappe.db.add_index.assert_not_called()

if __name__=="__main__":unittest.main()
