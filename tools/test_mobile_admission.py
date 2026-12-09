import pathlib,sys,unittest
from types import SimpleNamespace as Row
from unittest.mock import Mock,patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import mobile_admission as a

class AdmissionTests(unittest.TestCase):
    def test_missing_schema_preserves_legacy(self):
        db=Row(table_exists=Mock(return_value=False),sql=Mock())
        with patch.object(a.frappe,"db",db):
            self.assertFalse(a.busy("agent"));self.assertFalse(a.owns_parent("parent"))
            db.sql.assert_not_called()
    def test_unresolved_provider_blocks_after_race_closed(self):
        db=Row(table_exists=Mock(return_value=True),sql=Mock(side_effect=[[],[("leg",)]]))
        with patch.object(a.frappe,"db",db):
            self.assertTrue(a.busy("agent",locking=True))
            self.assertIn("for update",db.sql.call_args.args[0])
            self.assertEqual(db.sql.call_args.args[1],("agent","Closed"))
    def test_exact_parent_exclusion_for_private_coordinator(self):
        db=Row(table_exists=Mock(return_value=True),sql=Mock(return_value=[]))
        with patch.object(a.frappe,"db",db):
            self.assertFalse(a.busy("agent",parent="parent",locking=True))
            for call in db.sql.call_args_list:
                self.assertIn("parent_call!=%s",call.args[0])
                self.assertEqual(call.args[1][-1],"parent")
    def test_parent_remains_owned_until_closed(self):
        db=Row(table_exists=Mock(return_value=True),sql=Mock(return_value=[("race",)]))
        with patch.object(a.frappe,"db",db):
            self.assertTrue(a.owns_parent("parent",locking=True))
            self.assertEqual(db.sql.call_args.args[1],("parent",))
            self.assertIn("phase!='closed'",db.sql.call_args.args[0])
if __name__=="__main__":unittest.main()
