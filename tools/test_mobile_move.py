import pathlib,sys,unittest
from unittest.mock import patch,Mock
from types import SimpleNamespace as Row
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import mobile_move as m,mobile_media as media,mobile_race as race
from onechat.calling.signaling import SignalError
class MoveTests(unittest.TestCase):
    def setUp(self):
        self.state=race.RaceState("a"*32,"b"*32,"c"*32,140,1,"active","system","system")
        self.doc=Row(name="parent",agent="agent",account="account",phone_id="123",browser_digest="d"*64)
        self.current=Row(status="Connected",agent="agent",agent_device_digest="d"*64)
        self.leg=Row(status="Connecting",accepted=1,answer_applied=1,provider_id="call")
    def proof(self,action):
        target="whatsapp" if action=="handoff_commit" else "system"
        loser="system" if target=="whatsapp" else "whatsapp"
        return dict(epoch=self.state.epoch,revision=1,handoff=False,last_effect=m.effect(self.state,action)["effect"],active=target,isolated=loser,closing=False,caller="connected",**{target:"connected",loser:"absent"})
    def test_exact_effect_proof(self):
        for action in ("handoff_commit","handoff_abort"):
            proof=self.proof(action)
            self.assertTrue(m.proof(self.state,proof,action))
            self.assertFalse(m.proof(self.state,{**proof,"handoff":True},action))
            self.assertEqual(media.validate_fields("handoff_finish",m.effect(self.state,action)),m.effect(self.state,action))
    def test_committed_duplicate_provider_event_does_not_terminate_target(self):
        with patch.object(m,"read",return_value=m.Move("commit")),patch.object(m.provider,"save") as save,patch.object(m.provider,"close_intent") as close:
            self.assertTrue(m.route_candidate(self.leg,self.doc,self.state,Row(kind="accepted")))
            save.assert_called_once_with(self.leg);close.assert_not_called()
    def test_confirmed_commit_requires_current_provider_leg(self):
        with patch.object(m,"read",return_value=m.Move("commit")),patch.object(m.provider,"lock",return_value=(self.leg,self.doc,self.state)),patch.object(m,"source"),patch.object(m,"status",return_value=self.proof("handoff_commit")),patch.object(m,"publish_handset",return_value="active") as publish,patch.object(m,"fail_parent",return_value="released") as fail:
            self.assertEqual(m.step(self.doc,self.state,self.current),"active")
            self.leg.status="Closed"
            self.assertEqual(m.step(self.doc,self.state,self.current),"released")
            publish.assert_called_once();fail.assert_called_once()
    def test_abort_reconciles_a_previously_committed_target(self):
        with patch.object(m,"read",return_value=m.Move("abort")),patch.object(m.provider,"lock",return_value=(self.leg,self.doc,self.state)),patch.object(m,"source"),patch.object(m,"status",return_value=self.proof("handoff_commit")),patch.object(m,"publish_handset",return_value="active") as publish:
            self.assertEqual(m.step(self.doc,self.state,self.current),"active")
            publish.assert_called_once()
    def test_expiry_or_permission_revocation_stages_abort_before_effect(self):
        with patch.object(m,"read",return_value=m.Move()),patch.object(m.provider,"lock",return_value=(self.leg,self.doc,self.state)),patch.object(m,"source"),patch.object(m,"status",side_effect=SignalError("timeout")),patch.object(m.provider,"identity",side_effect=SignalError("revoked")),patch.object(m,"save") as save,patch.object(m.media,"call") as call:
            self.assertEqual(m.step(self.doc,self.state,self.current),"moving")
            save.assert_called_once_with(self.doc,m.Move("abort"));call.assert_not_called()
if __name__=="__main__":unittest.main()
