import pathlib,sys,unittest
from dataclasses import replace
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.collaboration.endpoint_verification import Binding,issue,matches
from onechat.collaboration.identity_review import Evidence,summarize

class ProofTests(unittest.TestCase):
    def test_account_sender_agent_site_bound(self):
        b=Binding("site","account","agent","sender")
        c,t=issue(b,1000)
        self.assertTrue(matches(c,b,t,1001,authenticated_webhook=True,unused=True))
        for field in ("site","account","agent","sender"):
            self.assertFalse(matches(c,replace(b,**{field:"other"}),t,1001,authenticated_webhook=True,unused=True))
    def test_expiry_replay_webhook_and_token(self):
        b=Binding("site","account","agent","sender")
        c,t=issue(b,1000)
        for token,now,auth,unused in ((t,1300,True,True),(t,999,True,True),(t,1001,False,True),(t,1001,True,False),("0"*64,1001,True,True)):
            self.assertFalse(matches(c,b,token,now,authenticated_webhook=auth,unused=unused))
        self.assertNotIn(t,repr(c))
        self.assertNotEqual(issue(b,1000)[1],t)
    def test_invalid_lifetime(self):
        b=Binding("s","a","u","p")
        for ttl in (0,301,True):
            with self.assertRaises(ValueError):issue(b,1,ttl)

class ReviewTests(unittest.TestCase):
    def test_no_guess_or_verification(self):
        self.assertEqual(summarize([]),{"state":"unclassified","candidates":[],"verified":False})
        self.assertEqual(summarize([Evidence("a","email")])["state"],"unclassified")
        self.assertEqual(summarize([Evidence("a","linked_user"),Evidence("a","linked_employee")]),
            {"state":"candidate","candidates":[{"user":"a","evidence":["linked_employee","linked_user"]}],"verified":False})
    def test_conflict(self):
        self.assertEqual(summarize([Evidence("a","linked_user"),Evidence("b","linked_user")])["state"],"conflict")
if __name__=="__main__":unittest.main()
