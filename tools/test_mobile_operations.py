import pathlib,sys,unittest
from types import SimpleNamespace as Row
from unittest.mock import patch,Mock
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import mobile_operations as op
class OperationsTests(unittest.TestCase):
    def test_account_scope_allowlist(self):
        db=Row(table_exists=lambda _:True,sql=Mock(return_value=[("Unknown",2),("Closed",10),("bad",99)]))
        with patch.object(op.frappe,"db",db):
            self.assertEqual(op.counts(op.provider.DOCTYPE,"status",op.LEG_STATES,"account"),{"Unknown":2,"Closed":10})
            self.assertEqual(db.sql.call_args.args[1],("account",))
            with self.assertRaises(ValueError):op.counts("Other","status",op.LEG_STATES,"account")
    def test_disabled_does_not_probe_media(self):
        with patch("onechat.calling.settings.guard") as guard,patch.object(op.runtime,"configured",return_value=False),patch.object(op.provider,"enabled",return_value=False),patch.object(op.provider,"ready",return_value=True),patch.object(op.routing,"enabled",return_value=False),patch.object(op,"workers",return_value=None),patch.object(op,"counts",side_effect=[{},{"Ending":1,"Unknown":2}]),patch.object(op.executor,"available") as media:
            result=op.summary("account")
            guard.assert_called_once_with("account");media.assert_not_called()
            self.assertEqual(result["unresolved"],3)
            self.assertFalse(result["live_acceptance_confirmed"])
if __name__=="__main__":unittest.main()
