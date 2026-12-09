import pathlib,sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import mobile_media as m,mobile_race as r,mobile_race_store as store
from onechat.calling.signaling import SignalError

def state():
    s=r.RaceState.begin("a"*32,"b"*32,"c"*32,100,140)
    return s.select("whatsapp",s.whatsapp,101,authenticated=True,media_ready=True,authorized=True)[0]
def proof(s,head,**kw):
    return dict(dict(epoch=s.epoch,revision=s.revision,last_effect=head["id"],closing=False,active="",isolated="system",system="absent",whatsapp="connected",caller="connected",answered=True),**kw)
class TestMedia(unittest.TestCase):
    def test_cross_language_effect_id(self):
        s=state();head=store.expected_effects(s)[0]
        self.assertEqual(head["id"],"aea71d464d5ac1a525d1851adf89864cd6924eda761b2048a62efdd9a356110a")
        self.assertEqual(m.fields_for(s,head)["effect"],head["id"])
    def test_no_override_or_unknown_fields(self):
        for value in ({"epoch":"a"*32,"site":"other"},{"epoch":"a"*32,"op":"close"},{"epoch":"x"},None):
            with self.assertRaises(SignalError):m.validate_fields("mobile_status",value)
        with self.assertRaises(SignalError):m.validate_fields("close",{"epoch":"a"*32})
    def test_exact_phase_revision_and_candidate(self):
        s=state();head=store.expected_effects(s)[0]
        for delta in ({"revision":0},{"candidate":s.whatsapp},{"id":"0"*64},{"op":"activate"}):
            with self.assertRaises(SignalError):m.fields_for(s,{**head,**delta})
    def test_activation_confirmation_requires_real_connected_peers(self):
        s=state();head=store.expected_effects(s)[1]
        yes=proof(s,head,active="whatsapp")
        self.assertTrue(m.confirmed(s,head,yes))
        for delta in ({"caller":"disconnected"},{"whatsapp":"connecting"},{"answered":False},{"system":"connected"},{"active":""},{"revision":2},{"last_effect":"x"},{"closing":True}):
            self.assertFalse(m.confirmed(s,head,{**yes,**delta}))
    def test_isolation_confirmation_requires_absent_loser(self):
        s=state();head=store.expected_effects(s)[0];yes=proof(s,head)
        self.assertTrue(m.confirmed(s,head,yes))
        self.assertFalse(m.confirmed(s,head,{**yes,"system":"connected"}))
        self.assertFalse(m.confirmed(s,head,{**yes,"active":"whatsapp"}))
    def test_no_authority_no_media_io(self):
        s=state();head=store.expected_effects(s)[1]
        with patch.object(m,"call") as call:
            self.assertFalse(m.execute_effect("site","phone","parent",s,head));call.assert_not_called()
    def test_recovery_reads_before_effect_retry(self):
        s=state();head=store.expected_effects(s)[0]
        with patch.object(m,"status",return_value=proof(s,head)),patch.object(m,"call") as call:
            self.assertTrue(m.execute_effect("site","phone","parent",s,head));call.assert_not_called()
    def test_stale_or_unconfirmed_effect_not_acknowledged(self):
        s=state();head=store.expected_effects(s)[0]
        with patch.object(m,"status",return_value=proof(s,head,revision=2)),patch.object(m,"call") as call:
            self.assertFalse(m.execute_effect("site","phone","parent",s,head));call.assert_not_called()
        with patch.object(m,"status",side_effect=[proof(s,head,revision=0,isolated="",last_effect=""),proof(s,head,system="connected")]),patch.object(m,"call",return_value={"ok":True}) as call:
            self.assertFalse(m.execute_effect("site","phone","parent",s,head));call.assert_called_once()
    def test_transport_timeout_not_confirmation(self):
        s=state();head=store.expected_effects(s)[0]
        with patch.object(m,"status",return_value=proof(s,head,revision=0,isolated="",last_effect="")),patch.object(m,"call",side_effect=SignalError("timeout")):
            self.assertFalse(m.execute_effect("site","phone","parent",s,head))
    def test_close_proof_requires_no_active_endpoint(self):
        s,_=state().close();head=store.expected_effects(s)[0]
        yes=proof(s,head,closing=True)
        self.assertTrue(m.confirmed(s,head,yes))
        self.assertFalse(m.confirmed(s,head,{**yes,"active":"whatsapp"}))
if __name__=="__main__":unittest.main()
