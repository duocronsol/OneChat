"""Synthetic orchestration boundary tests; no external transport or DB writes."""
import pathlib,sys,unittest
from types import SimpleNamespace as Row
from unittest.mock import Mock,patch
from contextlib import ExitStack
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import mobile_runtime as rt,mobile_race as r,mobile_ring_schedule as schedule
from onechat.calling import mobile_browser as browser,mobile_parent as parent

class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.doc=Row(name="a"*64,agent="agent",account="account",phone_id="123",endpoint_revision=2,policy_revision=7,browser_digest="d"*64)
        self.state=r.RaceState.begin("a"*32,"b"*32,"c"*32,100,145)
        self.current=Row(status="Queued",agent=None)
        self.leg=Row(name=self.state.whatsapp,status="Reserved")
        self.stack.enter_context(patch.object(rt.frappe,"db",Row(get_value=Mock(return_value="agent"))))
        self.stack.enter_context(patch.object(rt.frappe,"local",Row(site="fixture.local")))
        self.stack.enter_context(patch.object(rt.frappe,"publish_realtime"))
        self.stack.enter_context(patch.object(rt,"enabled",return_value=True))
        self.stack.enter_context(patch.object(rt.time,"time",return_value=101))
        self.lock=self.stack.enter_context(patch.object(rt.store,"locked",side_effect=lambda *a:(self.doc,self.state,[])))
        self.stack.enter_context(patch.object(rt.parent,"exact_parent",side_effect=lambda d:self.current))
        self.stack.enter_context(patch.object(rt.store,"scope"))
        self.stack.enter_context(patch.object(rt.store,"schedule_for",return_value=schedule.Schedule.plan("parallel",100,145)))
        self.browser=self.stack.enter_context(patch.object(rt.browser,"select_ready",return_value=False))
        self.provider=self.stack.enter_context(patch.object(rt.provider,"lock",side_effect=lambda *a:(self.leg,self.doc,self.state)))
        self.dispatch=self.stack.enter_context(patch.object(rt,"enqueue_dispatch",return_value="scheduled"))
        self.select=self.stack.enter_context(patch.object(rt.provider,"select_ready",return_value=False))
        self.stage=self.stack.enter_context(patch.object(rt.store,"stage"))
    def test_browser_readiness_precedes_delayed_dispatch(self):
        self.browser.return_value=True
        self.assertEqual(rt.step(self.doc.name),"selected")
        self.dispatch.assert_not_called()
    def test_parallel_dispatches_only_reserved_candidate(self):
        self.assertEqual(rt.step(self.doc.name),"offering")
        self.dispatch.assert_called_once_with(self.leg.name)
        self.leg.status="Unknown";self.dispatch.reset_mock()
        self.assertEqual(rt.step(self.doc.name),"offering")
        self.dispatch.assert_not_called()
    def test_sequential_fallback_waits_and_decline_advances(self):
        with patch.object(rt.store,"schedule_for",return_value=schedule.Schedule.plan("system_first",100,145,15)):
            self.assertEqual(rt.step(self.doc.name),"offering")
            self.dispatch.assert_not_called()
            self.state,_=self.state.decline("system",self.state.system,101,authenticated=True)
            self.assertEqual(rt.step(self.doc.name),"offering")
            self.dispatch.assert_called_once_with(self.leg.name)
    def test_provider_acceptance_has_separate_selection_gate(self):
        self.leg.status="Connecting";self.select.return_value=True
        self.assertEqual(rt.step(self.doc.name),"selected")
        self.select.assert_called_once_with(self.leg.name);self.dispatch.assert_not_called()
    def test_expired_or_ended_parent_stages_close_without_dial(self):
        self.current.status="Completed"
        self.assertEqual(rt.step(self.doc.name),"closing")
        self.stage.assert_called_once_with(self.doc.name,"agent",self.state.epoch,0,"close")
        self.dispatch.assert_not_called()
    def test_selected_executes_exact_journal_head_and_projects_parent(self):
        self.state,_=self.state.select("system",self.state.system,101,authenticated=True,media_ready=True,authorized=True)
        with patch.object(rt.provider,"execute_journal",return_value={"phase":"active"}) as run:
            self.assertEqual(rt.step(self.doc.name),"projected")
            run.assert_called_once_with(self.doc.name,"agent",self.state.epoch,1,publish_parent=True)
    def test_closing_only_runs_cleanup_executor(self):
        self.state,_=self.state.close()
        with patch.object(rt.executor,"execute_head",return_value={"phase":"closed"}) as run:
            self.assertEqual(rt.step(self.doc.name),"released")
            run.assert_called_once_with(self.doc.name,"agent",self.state.epoch,1,cleanup_only=True,publish_parent=True)
            self.dispatch.assert_not_called()
    def test_browser_winner_promoted_before_retirement(self):
        self.state,_=self.state.select("system",self.state.system,101,authenticated=True,media_ready=True,authorized=True)
        self.state=self.state.confirmed("activate","system",102,authorized=True)
        self.current.status="Connected";self.current.agent="agent"
        with patch.object(rt.media,"promote_system",return_value=False) as promote,patch.object(rt.parent,"retire_system") as retire:
            self.assertEqual(rt.step(self.doc.name),"promoting");retire.assert_not_called()
            promote.return_value=True
            self.assertEqual(rt.step(self.doc.name),"retired");retire.assert_called_once()
    def test_disabled_start_never_reads_provider_or_media(self):
        with patch.object(rt,"enabled",return_value=False),patch.object(rt.executor,"available") as available:
            self.assertFalse(rt.start(self.doc.name));available.assert_not_called()
    def test_queue_contains_only_parent_key(self):
        with patch.object(rt.frappe,"enqueue") as enqueue:
            rt.enqueue(self.doc.name)
            args=enqueue.call_args.kwargs
            self.assertEqual(args["name"],self.doc.name)
            self.assertEqual(args["queue"],rt.QUEUE)
            self.assertTrue(args["deduplicate"] and args["enqueue_after_commit"])
    def test_worker_commits_before_next_step(self):
        order=[]
        def step(name):order.append("step");return "selected" if len(order)==1 else "closed"
        with patch.object(rt.store,"ready",return_value=True),patch.object(rt.provider,"ready",return_value=True),patch.object(rt.frappe,"db",Row(exists=lambda *a:True,commit=lambda:order.append("commit"))),patch.object(rt,"step",side_effect=step),patch.object(rt.time,"sleep"):
            rt.run(self.doc.name)
        self.assertEqual(order,["step","commit","step","commit"])

if __name__=="__main__":unittest.main()
