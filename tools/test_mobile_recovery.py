import pathlib,sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import mobile_media as m,mobile_race as r,mobile_race_store as store
from onechat.calling.signaling import SignalError

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.state,_=r.RaceState.begin("a"*32,"b"*32,"c"*32,100,140).close()
        self.head=store.expected_effects(self.state)[-1]
    def test_final_close_requires_release_and_absent_peers(self):
        st=dict(epoch=self.state.epoch,revision=self.state.revision,last_effect=self.head["id"],closing=True,active="",system="absent",whatsapp="absent",released=True)
        self.assertTrue(m.confirmed(self.state,self.head,st))
        self.assertFalse(m.confirmed(self.state,self.head,{**st,"released":False}))
        self.assertFalse(m.confirmed(self.state,self.head,{**st,"system":"connected"}))
    def test_missing_or_unbound_media_requires_positive_probe(self):
        with patch.object(m,"status",side_effect=SignalError("unavailable")),patch.object(m,"probe",return_value={"present":False,"bound":False,"matching":False}):
            self.assertTrue(m.execute_effect("site","123","parent",self.state,self.head))
        with patch.object(m,"status",side_effect=SignalError("unavailable")),patch.object(m,"probe",side_effect=SignalError("timeout")):
            self.assertFalse(m.execute_effect("site","123","parent",self.state,self.head))
        with patch.object(m,"status",side_effect=SignalError("unavailable")),patch.object(m,"probe",return_value={"present":True,"bound":True,"matching":False}):
            self.assertFalse(m.execute_effect("site","123","parent",self.state,self.head))
    def test_no_promotion_for_mobile_winner(self):
        state,_=r.RaceState.begin("a"*32,"b"*32,"c"*32,100,140).select("whatsapp","c"*32,101,authenticated=True,media_ready=True,authorized=True)
        state=state.confirmed("activate","whatsapp",102,authorized=True)
        with patch.object(m,"call") as call:
            self.assertFalse(m.promote_system("site","123","parent",state));call.assert_not_called()
if __name__=="__main__":unittest.main()
