import pathlib,sys,unittest
from dataclasses import replace
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.collaboration.mirror_policy import Participant,ReplyRoute,classify,requested_default,delivery_plan,route_reply
A=Participant("agent-a","agent",True,True,True,True,True)
B=Participant("agent-b","agent",True,True,True,True,True)
C=Participant("contact-c","external",True,True,True,True,True)
class MirrorTest(unittest.TestCase):
    def plan(self,**kwargs):
        return delivery_plan(**dict(dict(kind="dm",mode="relay",participants=(A,B),enabled=True,epoch=2,event_epoch=2,content="text",account_ready=True),**kwargs))
    def test_transport_not_customer_identity(self):
        self.assertEqual(classify(),"contact")
        self.assertEqual(classify(verified_agent=True,linked_customer=True),"agent")
        self.assertEqual(classify(linked_customer=True),"customer")
    def test_group_default_not_channel(self):
        self.assertFalse(requested_default("dm",(A,B)))
        self.assertFalse(requested_default("group",(A,B)))
        self.assertTrue(requested_default("group",(A,B),group_replica=True))
        self.assertTrue(requested_default("group",(A,C)))
        self.assertFalse(requested_default("channel",(A,C),group_replica=True))
    def test_revision_forward_only(self):
        self.assertEqual(self.plan(event_epoch=1).state,"off_or_stale")
        self.assertEqual(self.plan(enabled=False).state,"off_or_stale")
        self.assertEqual(self.plan(kind="channel").state,"off_or_stale")
    def test_private_content_never_mirrors(self):
        for content in ("private_note","audit","typing","call","internal_action","unknown"):
            self.assertEqual(self.plan(content=content).state,"local_only")
    def test_verified_consented_roster(self):
        for p in (replace(B,verified=False),replace(B,consent=False),replace(B,active=False),replace(B,kind="unknown")):
            self.assertEqual(self.plan(participants=(A,p)).state,"consent_or_identity_pending")
        self.assertEqual(self.plan(participants=(A,A)).state,"invalid_roster")
        self.assertEqual(self.plan(source="outsider").state,"invalid_source")
    def test_relay_echo_and_window(self):
        self.assertEqual(self.plan().recipients,("agent-a","agent-b"))
        self.assertEqual(self.plan(source="agent-a").recipients,("agent-b",))
        self.assertEqual(self.plan(participants=(A,replace(B,window_open=False))).state,"window_closed")
        self.assertEqual(self.plan(account_ready=False).state,"account_unavailable")
    def test_native_group_requires_actual_roster_and_joins(self):
        args=dict(kind="group",mode="native_group",participants=(A,B,C))
        self.assertEqual(self.plan(**args).state,"group_not_ready")
        self.assertEqual(self.plan(**args,native_group_ready=True,roster_matches=True).state,"native_group_ready")
        self.assertEqual(self.plan(**args,native_group_ready=True,roster_matches=True,source=A.identity).state,"ingest_only")
        self.assertEqual(self.plan(mode="native_group",native_group_ready=True,roster_matches=True).state,"unsupported_mode")
        args["participants"]=(A,B,replace(C,joined=False))
        self.assertEqual(self.plan(**args,native_group_ready=True,roster_matches=True).state,"group_not_ready")
    def test_exact_reply_route_no_ambiguity_or_old_epoch(self):
        r=ReplyRoute("business","agent-a","thread-1","wamid.1",2)
        base=dict(account="business",sender="agent-a",reply_id="wamid.1",routes=(r,),epoch=2,member_active=True,enabled=True)
        self.assertEqual(route_reply(**base),"thread-1")
        for k,v in (("account","other"),("sender","agent-b"),("reply_id",""),("epoch",3),("enabled",False),("member_active",False),("routes",(r,replace(r,thread="thread-2")))):
            self.assertIsNone(route_reply(**dict(base,**{k:v})))
if __name__=="__main__":unittest.main()
