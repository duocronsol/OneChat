import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import managed_relay as r
S="x"*64
D={"version":1,"sites":["a.example"],"turn":["turn:relay.example:3478"],"secret":S,"stun":["stun:relay.example:3478"]}
class TestRelay(unittest.TestCase):
    def test_enrollment(self):
        self.assertEqual(r.resolve({},"a.example",lambda:D)["source"],"host")
        self.assertEqual(r.resolve({},"b.example",lambda:D)["source"],"missing")
    def test_internal_override(self):
        c={"onechat_internal_turn":["turn:manual.example"],"onechat_internal_turn_secret":S,"onechat_voice_browser_turn":[]}
        self.assertEqual(r.resolve(c,"a.example",lambda:D)["turn"],["turn:manual.example"])
    def test_partial_override(self):
        self.assertEqual(r.resolve({"onechat_voice_browser_turn":[]},"a.example",lambda:D)["source"],"site_incomplete")
    def test_stun_only(self):
        self.assertEqual(r.resolve({"onechat_voice_browser_stun":["stun:elsewhere"]},"a.example",lambda:D)["source"],"host")
    def test_optout(self):
        self.assertEqual(r.resolve({"onechat_internal_managed_relay_disabled":1},"a.example",lambda:D)["source"],"missing")
    def test_legacy_override(self):
        c={"onechat_voice_browser_turn":["turn:external.example"],"onechat_voice_turn_secret":S}
        self.assertEqual(r.resolve(c,"a.example",lambda:D)["source"],"site")
if __name__=="__main__":unittest.main()
