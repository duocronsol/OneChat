import pathlib,sys,unittest
from types import SimpleNamespace as Row
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import mobile_provider as p,mobile_race as r
from onechat.calling.signaling import SignalError
from onechat.calling.outbound_events import Event

class ProviderTests(unittest.TestCase):
    def test_account_context_approval_is_bounded_and_explicit(self):
        for malformed in (None,"account",[],[True],[""],["x"*141],["account"]*101):
            self.assertEqual(p.approved_accounts(malformed),frozenset())
        self.assertEqual(p.approved_accounts(["account","other","account"]),frozenset(("account","other")))
        with patch.object(p,"ready",return_value=True),patch.object(p.executor,"pilot_enabled",return_value=True),patch.object(p.frappe,"conf",{"onechat_mobile_provider_customer_pilot":True,"onechat_mobile_provider_customer_accounts":["account"]}):
            self.assertTrue(p.enabled("account"))
            self.assertFalse(p.enabled("other"))
            self.assertTrue(p.enabled())
    def test_no_permission_no_media_bind(self):
        from unittest.mock import Mock
        # Provider dispatch tests below verify the first permission check
        # precedes any bind; absence of provider credentials is not approval.
        with patch.object(p,"enabled",return_value=False),patch.object(p.media,"bind") as bind:
            self.assertEqual(p.dispatch("a"*32),"disabled")
            bind.assert_not_called()
    def test_destination_digest_scope(self):
        v=p.destination_digest("a","123","12025550101")
        self.assertEqual(len(v),64)
        self.assertNotIn("12025550101",v)
        self.assertNotEqual(v,p.destination_digest("b","123","12025550101"))
        self.assertNotEqual(v,p.destination_digest("a","456","12025550101"))
        with self.assertRaises(SignalError):p.destination_digest("a","123","+12025550101")
    def test_provider_key_scope(self):
        self.assertNotEqual(p.provider_key("a","123","id"),p.provider_key("a","456","id"))
        self.assertNotEqual(p.provider_key("a","123","id"),p.provider_key("b","123","id"))
    def test_dispatch_gate_before_any_db_lock_or_network(self):
        with patch.object(p,"enabled",return_value=False),patch.object(p,"lock") as lock,patch.object(p.executor,"available") as available:
            self.assertEqual(p.dispatch("a"*32),"disabled")
            lock.assert_not_called();available.assert_not_called()
    def test_media_gate_before_lock(self):
        with patch.object(p,"enabled",return_value=True),patch.object(p.executor,"available",return_value=False),patch.object(p,"lock") as lock:
            self.assertEqual(p.dispatch("a"*32),"disabled");lock.assert_not_called()
    def test_activation_gate(self):
        with patch.object(p,"enabled",return_value=False),patch.object(p,"scope") as scope:
            self.assertFalse(p.activation_authorizer(None,None,None));scope.assert_not_called()
    def test_exact_immutable_leg_binding(self):
        state=r.RaceState.begin("a"*32,"b"*32,"c"*32,100,140)
        doc=Row(name="parent",agent="agent",account="account",phone_id="123",endpoint_revision=2,policy_revision=3)
        leg=Row(parent_call=doc.name,agent=doc.agent,account=doc.account,phone_id=doc.phone_id,epoch=state.epoch,name=state.whatsapp,endpoint_revision=2,policy_revision=3)
        self.assertTrue(p.matches(leg,doc,state))
        for field in vars(leg):
            old=getattr(leg,field);setattr(leg,field,"changed")
            self.assertFalse(p.matches(leg,doc,state));setattr(leg,field,old)
    def test_no_media_proof_from_provider_status_only(self):
        state=r.RaceState.begin("a"*32,"b"*32,"c"*32,100,140)
        doc=Row(name="parent")
        leg=Row(status="Connecting",accepted=1,answer_applied=0,provider_id="id",phone_id="123")
        with patch.object(p,"enabled",return_value=True),patch.object(p,"lock",return_value=(leg,doc,state)),patch.object(p.media,"status") as media:
            self.assertFalse(p.candidate_ready(state.whatsapp));media.assert_not_called()
    def test_unknown_provider_id_never_replayed(self):
        leg=Row(status="Unknown",provider_id=None)
        with patch.object(p,"lock",return_value=(leg,None,None)),patch("onechat.calling.meta.send") as send:
            self.assertEqual(p.cleanup("a"*32),"Unknown");send.assert_not_called()
    def test_remapped_cleanup_denied(self):
        leg=Row(status="Ending",provider_id="id",account="a",phone_id="123",business_id="456")
        account=Row(phone_id="999",business_id="456")
        with patch.object(p,"lock",return_value=(leg,None,None)),patch.object(p.frappe,"get_doc",return_value=account),patch("onechat.calling.meta.send") as send:
            self.assertEqual(p.cleanup("a"*32),"Ending");send.assert_not_called()
    def test_no_unscoped_event_when_schema_missing(self):
        with patch.object(p,"ready",return_value=False),patch.object(p,"lock") as lock:
            self.assertFalse(p.route("a","123",Event("id","accepted","12025550101")));lock.assert_not_called()

# No database commits or network calls: stand-alone fake transport tests.
class LifecycleTests(unittest.TestCase):
    def fixture(self):
        import time
        s=r.RaceState.begin("a"*32,"b"*32,"c"*32,int(time.time()),int(time.time())+40)
        doc=Row(name="parent",agent="agent",account="account",phone_id="123",endpoint_revision=2,policy_revision=3)
        leg=Row(name=s.whatsapp,parent_call="parent",agent="agent",account="account",phone_id="123",business_id="456",epoch=s.epoch,endpoint_revision=2,policy_revision=3,destination_digest=p.destination_digest("account","123","12025550101"),status="Reserved",deadline=None,provider_id=None,provider_key=None,accepted=0,answer_applied=0,terminate_confirmed=0,failure_stage=None)
        return leg,doc,s
    def test_before_send_order_and_uncertain_result(self):
        from contextlib import ExitStack
        from unittest.mock import Mock
        leg,doc,s=self.fixture()
        events=[]
        fake_graph=Mock(side_effect=TimeoutError("simulated timeout"))
        account=Row(name="account",phone_id="123",business_id="456")
        def commit():events.append(("commit",leg.status))
        def send(*args,**kwargs):
            events.append(("fake_send",leg.status))
            self.assertEqual(events[-2],("commit","Dispatching"))
            return fake_graph(*args,**kwargs)
        with ExitStack() as x:
            for target,attr,value in [(p,"enabled",True),(p.executor,"available",True),(p,"expired",False),(p,"lock",(leg,doc,s)),(p,"identity",(account,"12025550101")),(p.media,"bind",{"ok":True}),(p.media,"negotiate",{"sdp":"v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\n"}),(p.readiness,"provider_check",{"can_call":True})]:
                x.enter_context(patch.object(target,attr,return_value=value))
            x.enter_context(patch.object(p.frappe,"local",Row(site="isolated.local")))
            x.enter_context(patch.object(p.store,"schedule_for",return_value=Row(mobile_allowed=lambda *args:True)))
            x.enter_context(patch.object(p,"save"))
            x.enter_context(patch.object(p,"deadline"))
            x.enter_context(patch.object(p.frappe,"db",Row(commit=commit,rollback=lambda:None)))
            x.enter_context(patch("onechat.whatsapp.accounts.graph",side_effect=send))
            self.assertEqual(p.dispatch(leg.name),"Unknown")
            self.assertEqual(leg.status,"Unknown")
            self.assertEqual(p.dispatch(leg.name),"Unknown")
            fake_graph.assert_called_once()
            self.assertEqual(events,[("commit","Preparing"),("commit","Preparing"),("commit","Dispatching"),("fake_send","Dispatching")])
    def test_denied_permission_does_not_claim_or_send(self):
        from contextlib import ExitStack
        from unittest.mock import Mock
        leg,doc,s=self.fixture()
        account=Row(name="account",phone_id="123",business_id="456")
        fake_graph=Mock()
        commit=Mock()
        with ExitStack() as x:
            for target,attr,value in [(p,"enabled",True),(p.executor,"available",True),(p,"expired",False),(p,"lock",(leg,doc,s)),(p,"identity",(account,"12025550101")),(p.media,"bind",{"ok":True}),(p.media,"negotiate",{"sdp":"v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\n"}),(p.readiness,"provider_check",{"can_call":False})]:
                x.enter_context(patch.object(target,attr,return_value=value))
            x.enter_context(patch.object(p.frappe,"local",Row(site="isolated.local")))
            x.enter_context(patch.object(p.store,"schedule_for",return_value=Row(mobile_allowed=lambda *args:True)))
            x.enter_context(patch.object(p,"save"))
            x.enter_context(patch.object(p.frappe,"db",Row(commit=commit,rollback=lambda:None)))
            x.enter_context(patch("onechat.whatsapp.accounts.graph",fake_graph))
            self.assertEqual(p.dispatch(leg.name),"Closed")
            self.assertEqual(leg.failure_stage,"permission")
            fake_graph.assert_not_called();commit.assert_called_once()
            p.media.bind.assert_not_called()
    def test_browser_winner_while_permission_get_is_in_flight_never_sends(self):
        from contextlib import ExitStack
        from unittest.mock import Mock
        leg,doc,state=self.fixture()
        selected,_=state.select("system",state.system,int(p.time.time()),authenticated=True,media_ready=True,authorized=True)
        account=Row(name="account",phone_id="123",business_id="456")
        db=Row(commit=Mock(),rollback=Mock())
        with ExitStack() as x:
            for target,attr,value in [(p,"enabled",True),(p.executor,"available",True),(p,"expired",False),(p,"identity",(account,"12025550101")),(p.readiness,"provider_check",{"can_call":True})]:
                x.enter_context(patch.object(target,attr,return_value=value))
            x.enter_context(patch.object(p,"lock",side_effect=[(leg,doc,state),(leg,doc,selected)]))
            x.enter_context(patch.object(p.store,"schedule_for",return_value=Row(mobile_allowed=lambda *args:True)))
            x.enter_context(patch.object(p,"save"))
            x.enter_context(patch.object(p.frappe,"db",db))
            bind=x.enter_context(patch.object(p.media,"bind"))
            send=x.enter_context(patch("onechat.whatsapp.accounts.graph"))
            self.assertEqual(p.dispatch(leg.name),"Closed")
            self.assertEqual(db.commit.call_count,1)
            bind.assert_not_called();send.assert_not_called()

    def test_callback_scope_and_no_unbound_destination(self):
        from unittest.mock import Mock
        leg,doc,s=self.fixture()
        leg.status="Dispatching"
        db=Row(get_value=Mock(return_value=None),exists=Mock(return_value=True))
        with patch.object(p,"ready",return_value=True),patch.object(p.frappe,"db",db),patch.object(p,"lock",return_value=(leg,doc,s)),patch.object(p,"bind_provider") as bind:
            for account,phone,number in (("other","123","12025550101"),("account","other","12025550101"),("account","123","12025550102"),("account","123","")):
                self.assertTrue(p.route(account,phone,Event("id","accepted",number,leg.name),business_id="456"))
            bind.assert_not_called()
    def test_provider_acceptance_not_media_activation(self):
        leg,doc,s=self.fixture();leg.status="Connecting";leg.accepted=1;leg.answer_applied=1;leg.provider_id="id"
        status=dict(epoch=s.epoch,revision=0,closing=False,active="",caller="connected",whatsapp="connected",answered=True)
        with patch.object(p,"enabled",return_value=True),patch.object(p,"lock",return_value=(leg,doc,s)),patch.object(p,"identity"),patch.object(p,"expired",return_value=False),patch.object(p.frappe,"local",Row(site="isolated.local")),patch.object(p.media,"status",return_value=status) as media:
            self.assertTrue(p.candidate_ready(leg.name))
            for change in ({"epoch":"x"},{"revision":1},{"closing":True},{"active":"system"},{"whatsapp":"connecting"},{"answered":False}):
                media.return_value={**status,**change}
                self.assertFalse(p.candidate_ready(leg.name))

if __name__=="__main__":unittest.main()
