import sys,pathlib,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling.hold_policy import projection,change
class TestHold(unittest.TestCase):
    def setUp(self):self.doc=dict(status="Connected",caller_held=0,callee_held=0,hold_revision=0)
    def test_participant_hold(self):
        self.doc.update(change(self.doc,"caller",1,0))
        self.assertEqual(projection(self.doc,"callee"),dict(self_held=False,peer_held=True,hold_revision=1))
        self.assertEqual(self.doc["status"],"Connected")
    def test_both_hold_independently(self):
        self.doc.update(change(self.doc,"caller",1,0));self.doc.update(change(self.doc,"callee",1,1))
        self.doc.update(change(self.doc,"caller",0,2))
        self.assertTrue(projection(self.doc,"caller")["peer_held"])
        self.assertFalse(projection(self.doc,"caller")["self_held"])
        self.doc.update(change(self.doc,"callee",0,3))
        self.assertFalse(projection(self.doc,"caller")["peer_held"])
    def test_stale_and_replayed_request(self):
        self.doc.update(change(self.doc,"caller",1,0))
        self.assertEqual(change(self.doc,"caller",0,0),{})
        self.assertEqual(change(self.doc,"caller",1,1),{})
    def test_bad_input(self):
        for h,r in [(2,0),(None,0),(1,-1),(1,True),(1,"abc"),(1,1.0)]:
            with self.assertRaises(ValueError):change(self.doc,"caller",h,r)
    def test_wrong_role_and_phase(self):
        with self.assertRaises(ValueError):change(self.doc,"service",1,0)
        self.doc["status"]="Ringing"
        with self.assertRaises(ValueError):change(self.doc,"caller",1,0)
if __name__=="__main__":unittest.main()
