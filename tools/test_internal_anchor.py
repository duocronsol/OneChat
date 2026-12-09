import pathlib,sys,unittest
from types import SimpleNamespace as Row
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import internal_anchor as a
from onechat.calling.signaling import SignalError
class AnchorTests(unittest.TestCase):
    def test_proof_requires_two_signed_connected_peers(self):
        valid={"caller":"connected","agent":"connected","held":True,"outbound":False}
        self.assertTrue(a.connected(valid,held=True))
        for delta in ({"caller":"connecting"},{"agent":"absent"},{"outbound":True},{"held":1},{"held":False}):
            self.assertFalse(a.connected({**valid,**delta},held=True))
    def test_hold_requires_follow_up_proof(self):
        row=Row(name="a"*64,anchored=1)
        before={"caller":"connected","agent":"connected","outbound":False,"held":False}
        with patch.object(a,"control",side_effect=[before,{"ok":True},before]):
            with self.assertRaises(SignalError):a.confirm_hold(row,True)
        with patch.object(a,"control",side_effect=[before,{"ok":True},{**before,"held":True}]) as control:
            a.confirm_hold(row,True)
            self.assertEqual([x.args[1] for x in control.call_args_list],["status","hold","status"])
    def test_ordinary_p2p_cannot_call_private_sidecar(self):
        with patch("onechat.calling.client.request_voice") as call:
            with self.assertRaises(SignalError):a.control(Row(name="a"*64,anchored=0),"hold")
            call.assert_not_called()
if __name__=="__main__":unittest.main()
