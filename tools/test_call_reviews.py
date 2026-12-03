import pathlib
import sys
import types
import unittest
from datetime import datetime,timedelta
from unittest.mock import MagicMock,patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
frappe=types.ModuleType("frappe")
frappe._=lambda s:s
frappe.whitelist=lambda **kw:lambda f:f
frappe.db=MagicMock()
frappe.session=types.SimpleNamespace(user="agent")
frappe.PermissionError=PermissionError
def reject(message,exc=ValueError):raise exc(message)
frappe.throw=reject
frappe.publish_realtime=MagicMock()
frappe.get_doc=MagicMock()
utils=types.ModuleType("frappe.utils")
utils.now_datetime=lambda:datetime(2026,12,3,12)
utils.add_to_date=lambda dt,**kw:dt+timedelta(**kw)
utils.get_datetime=lambda dt:dt
agent=types.ModuleType("onechat.calling.agent")
agent.guard=MagicMock()
agent.visible=MagicMock(return_value=True)
ledger=types.ModuleType("onechat.calling.ledger")
ledger.CALL="OneChat Voice Call"
numbers=types.ModuleType("onechat.workspace.numbers")
numbers.hidden=lambda:[]
numbers.hidden_teams=lambda:[]
modules={"frappe":frappe,"frappe.utils":utils,"onechat.calling.agent":agent,"onechat.calling.ledger":ledger,"onechat.workspace.numbers":numbers}
with patch.dict(sys.modules,modules):
    from onechat.calling import reviews as r
    import onechat.workspace as workspace

class TestReviews(unittest.TestCase):
    def setUp(self):
        self.modules=patch.dict(sys.modules,modules);self.modules.start();self.addCleanup(self.modules.stop)
        self.prefs=patch.object(workspace,"numbers",numbers,create=True);self.prefs.start();self.addCleanup(self.prefs.stop)
        frappe.db.reset_mock();frappe.get_doc.reset_mock();frappe.publish_realtime.reset_mock()
        frappe.db.table_exists.return_value=True;frappe.db.exists.return_value=False
        agent.visible.return_value=True
        self.row=types.SimpleNamespace(name="call",contact="customer",status="Missed",account="account",queue_team=None,ended_at=utils.now_datetime())
        frappe.db.get_value.return_value=self.row
    def test_identity_scoped(self):
        self.assertNotEqual(r.key("a","bc"),r.key("ab","c"))
        self.assertNotEqual(r.key("a","call"),r.key("b","call"))
        self.assertEqual(len(r.key("a","call")),64)
    def test_idempotent_review(self):
        self.assertTrue(r.acknowledge("call")["reviewed"])
        frappe.get_doc.return_value.insert.assert_called_once_with(ignore_permissions=True)
        frappe.db.exists.return_value=True
        self.assertTrue(r.acknowledge("call")["reviewed"])
        self.assertEqual(frappe.get_doc.call_count,1)
        frappe.publish_realtime.assert_called_with("onechat_call_activity",{},user="agent",after_commit=True)
    def test_denied_never_inserts(self):
        agent.visible.return_value=False
        with self.assertRaises(PermissionError):r.acknowledge("call")
        frappe.get_doc.assert_not_called()
    def test_not_missed_or_expired(self):
        self.row.status="Completed"
        self.assertFalse(r.is_unreviewed(self.row))
        self.row.status="Missed";self.row.ended_at=utils.now_datetime()-timedelta(days=31)
        self.assertFalse(r.is_unreviewed(self.row))
        with self.assertRaises(PermissionError):r.acknowledge("call")
        frappe.get_doc.assert_not_called()
if __name__=="__main__":unittest.main()
