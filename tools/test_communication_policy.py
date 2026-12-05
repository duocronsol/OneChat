import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.collaboration.communication_policy import DEFAULT,normalize,requested_mode
class PolicyTest(unittest.TestCase):
    def test_default_and_override(self):
        self.assertEqual(requested_mode(DEFAULT,"parallel"),"system_only")
        p={**DEFAULT,"handoff_requested":True,"default_mode":"system_first"}
        self.assertEqual(requested_mode(p,"parallel"),"system_first")
        self.assertEqual(requested_mode({**p,"allow_override":True},"parallel"),"parallel")
    def test_invalid_policy(self):
        for fields in ({"daily_limit":0},{"daily_limit":True},{"fallback_seconds":31},{"mirror_requested":True},{"allow_manual":"true"},{"default_mode":[]},{"mirror_accounts":"a"},{"mirror_accounts":[None]},{"unknown":True}):
            with self.assertRaises(ValueError):normalize({**DEFAULT,**fields})
        self.assertEqual(normalize({**DEFAULT,"mirror_accounts":["b","a","a"]})["mirror_accounts"],["a","b"])
if __name__=="__main__":unittest.main()
