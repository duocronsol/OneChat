"""Qualified features default on, explicit rollback stays fail-closed."""
import pathlib,sys,unittest
from unittest.mock import patch,MagicMock
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import qualified_features as q,internal_anchor as a,internal_pair as p,internal_waiting as w,attended as t
class QualifiedFeatures(unittest.TestCase):
    def test_absent_and_explicit_rollback(self):
        for value,expected in ((None,True),(True,True),(1,True),(False,False),(0,False),("1",False),("bad",False)):
            with patch.object(q.frappe,"conf",{"flag":value}):
                self.assertIs(q.released("flag"),expected)
    def test_anchor_schema_is_mandatory(self):
        with patch.object(q.frappe,"conf",{}),patch.object(a.frappe,"db",MagicMock(table_exists=MagicMock(return_value=True),has_column=MagicMock(return_value=True))):
            self.assertTrue(a.configured())
            with patch.object(q.frappe,"conf",{a.GATE:False}):self.assertFalse(a.configured())
            with patch.object(a.frappe.db,"has_column",return_value=False):self.assertFalse(a.configured())
    def test_pair_waiting_attended_follow_rollback(self):
        with patch.object(q.frappe,"conf",{}),patch.object(a,"configured",return_value=True),patch.object(t,"schema",return_value=True),patch.object(w.frappe,"db",MagicMock(has_column=MagicMock(return_value=True))):
            self.assertTrue(p.enabled());self.assertTrue(w.enabled());self.assertTrue(t.enabled())
            with patch.object(q.frappe,"conf",{p.GATE:False}):
                self.assertFalse(p.enabled());self.assertFalse(w.enabled());self.assertFalse(t.enabled())
            with patch.object(q.frappe,"conf",{w.GATE:False,t.GATE:False}):
                self.assertTrue(p.enabled());self.assertFalse(w.enabled());self.assertFalse(t.enabled())
if __name__=="__main__":unittest.main()
