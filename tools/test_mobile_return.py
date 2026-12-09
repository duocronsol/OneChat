import pathlib,sys,unittest
from unittest.mock import patch,Mock
from types import SimpleNamespace as Row
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import mobile_return as m,mobile_media as media,mobile_race as race
from onechat.calling.signaling import SignalError
from dataclasses import replace

class ReturnTests(unittest.TestCase):
    def setUp(self):
        self.op=m.Return("a"*32,"b"*32,"c"*32,"d"*32,2,140,"e"*64)
        self.state=race.RaceState("d"*32,"f"*32,"c"*32,120,2,"active","whatsapp","whatsapp")
        self.doc=Row(name="parent",agent="agent",account="account",phone_id="123")
        self.current=Row(status="Connected",agent="agent",agent_device_digest=None)
        self.leg=Row(status="Connecting")
    def proof(self,action):
        active="system" if action=="handoff_commit" else "whatsapp"
        loser="whatsapp" if active=="system" else "system"
        return dict(epoch=self.op.epoch,revision=1,handoff=False,last_effect=self.op.effect(action)["effect"],active=active,isolated=loser,closing=False,caller="connected",**{active:"connected",loser:"absent"})
    def test_exact_signed_fields(self):
        self.assertEqual(media.validate_fields("handoff_bind",self.op.bind()),self.op.bind())
        for op in ("handoff_commit","handoff_abort"):
            self.assertEqual(media.validate_fields("handoff_finish",self.op.effect(op)),self.op.effect(op))
            with self.assertRaises(SignalError):media.validate_fields("handoff_finish",{**self.op.effect(op),"revision":2})
        with self.assertRaises(SignalError):media.validate_fields("mobile_effect",self.op.effect("handoff_commit"))
    def test_exact_acknowledgement(self):
        for action in ("handoff_commit","handoff_abort"):
            proof=self.proof(action)
            self.assertTrue(m.final_proof(self.op,proof,action))
            for delta in (dict(handoff=True),dict(revision=2),dict(caller="disconnected"),dict(last_effect="wrong"),dict(epoch="f"*32)):
                self.assertFalse(m.final_proof(self.op,{**proof,**delta},action))
    def test_provider_terminal_after_confirmed_commit_does_not_end_new_browser(self):
        op=replace(self.op,phase="commit");self.leg.status="Closed"
        with patch.object(m,"read",return_value=op),patch.object(m.provider,"lock",return_value=(self.leg,self.doc,self.state)),patch.object(m,"status",return_value=self.proof("handoff_commit")),patch.object(m,"retire_browser",return_value="retired") as retire,patch.object(m,"fail_parent") as fail:
            self.assertEqual(m.step(self.doc,self.state,self.current),"retired")
            retire.assert_called_once();fail.assert_not_called()
    def test_abort_reconciles_previously_committed_target(self):
        op=replace(self.op,phase="abort")
        with patch.object(m,"read",return_value=op),patch.object(m.provider,"lock",return_value=(self.leg,self.doc,self.state)),patch.object(m,"status",return_value=self.proof("handoff_commit")),patch.object(m,"retire_browser",return_value="retired") as retire:
            self.assertEqual(m.step(self.doc,self.state,self.current),"retired")
            retire.assert_called_once()
    def test_timeout_does_not_discard_ambiguous_journal(self):
        op=replace(self.op,phase="abort")
        with patch.object(m,"read",return_value=op),patch.object(m.provider,"lock",return_value=(self.leg,self.doc,self.state)),patch.object(m,"status",side_effect=SignalError("timeout")),patch.object(m,"authorize"),patch.object(m.media,"status",side_effect=SignalError("timeout")),patch.object(m,"save") as save,patch.object(m.frappe,"local",Row(site="site")):
            self.assertEqual(m.step(self.doc,self.state,self.current),"returning")
            save.assert_not_called()
    def test_positive_old_epoch_can_release_unbound_abort(self):
        op=replace(self.op,phase="abort")
        old=dict(epoch=self.state.epoch,revision=self.state.revision,active="whatsapp",whatsapp="connected",system="absent",closing=False)
        with patch.object(m,"read",return_value=op),patch.object(m.provider,"lock",return_value=(self.leg,self.doc,self.state)),patch.object(m,"status",side_effect=SignalError("missing")),patch.object(m,"authorize"),patch.object(m.media,"status",return_value=old),patch.object(m,"save") as save,patch.object(m.frappe,"local",Row(site="site")):
            self.assertEqual(m.step(self.doc,self.state,self.current),"active")
            save.assert_called_once_with(self.doc,None)
    def test_deadline_stages_abort_before_media_effect(self):
        op=replace(self.op,phase="commit")
        st=dict(epoch=op.epoch,revision=0,handoff=True,active="whatsapp",closing=False)
        with patch.object(m,"read",return_value=op),patch.object(m.provider,"lock",return_value=(self.leg,self.doc,self.state)),patch.object(m,"status",return_value=st),patch.object(m,"authorize"),patch.object(m.time,"time",return_value=140),patch.object(m,"save") as save,patch.object(m,"invoke") as invoke:
            self.assertEqual(m.step(self.doc,self.state,self.current),"returning")
            self.assertEqual(save.call_args.args[1].phase,"abort");invoke.assert_not_called()
if __name__=="__main__":unittest.main()
