import pathlib,sys,unittest
from unittest.mock import patch,Mock
from dataclasses import replace
from types import SimpleNamespace as Row
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import attended as a,mobile_media as media
from onechat.calling.signaling import SignalError

class TransferTest(unittest.TestCase):
    def setUp(self):
        self.op=a.Intent("agent","recipient","a"*64,"b"*32,"c"*32,"d"*64,"e"*64,200,"commit")
        self.doc=Row(name="parent",status="Held")
    def proof(self,action):
        return dict(epoch=self.op.epoch,candidate=self.op.candidate,revision=1,action=action,effect=self.op.effect(action)["effect"],held=action=="attended_abort",caller_connected=True,agent_connected=True,candidate_connected=False)
    def test_exact_signed_scope(self):
        for action in ("attended_commit","attended_abort"):
            effect=self.op.effect(action)
            self.assertEqual(media.validate_fields("attended_finish",effect),effect)
            with self.assertRaises(SignalError):media.validate_fields("attended_finish",{**effect,"revision":2})
            proof=self.proof(action)
            self.assertTrue(a.proof(self.op,proof,action))
            for delta in (dict(candidate="f"*32),dict(effect="wrong"),dict(candidate_connected=True),dict(agent_connected=False),dict(held=not proof["held"])):
                self.assertFalse(a.proof(self.op,{**proof,**delta},action))
    def test_lost_commit_response_reconciled_even_after_abort(self):
        with patch.object(a,"schema",return_value=True),patch.object(a,"lock_parties",return_value=(self.doc,replace(self.op,phase="abort"))),patch.object(a,"call",return_value=self.proof("attended_commit")),patch.object(a,"can_publish",return_value=True),patch.object(a,"publish") as publish:
            a.recover("parent");publish.assert_called_once()
    def test_revoked_target_is_not_published_after_commit(self):
        with patch.object(a,"schema",return_value=True),patch.object(a,"lock_parties",return_value=(self.doc,self.op)),patch.object(a,"call",return_value=self.proof("attended_commit")),patch.object(a,"can_publish",return_value=False),patch.object(a,"publish") as publish,patch.object(a,"fail_committed") as fail:
            a.recover("parent");publish.assert_not_called();fail.assert_called_once()
    def test_timeout_does_not_grant_absence(self):
        with patch.object(a,"schema",return_value=True),patch.object(a,"lock_parties",return_value=(self.doc,replace(self.op,phase="abort"))),patch.object(a,"call",side_effect=SignalError("timeout")),patch.object(a,"save") as save:
            a.recover("parent");save.assert_not_called()
    def test_unbound_exact_proof_releases_abort(self):
        with patch.object(a,"schema",return_value=True),patch.object(a,"lock_parties",return_value=(self.doc,replace(self.op,phase="abort"))),patch.object(a,"call",side_effect=[SignalError("missing"),dict(present=True,bound=False,matching=False,held=True,caller_connected=True,agent_connected=True)]),patch.object(a,"save") as save,patch.object(a,"notify"):
            a.recover("parent");self.assertEqual(save.call_args.args[1].phase,"cancelled")
if __name__=="__main__":unittest.main()
