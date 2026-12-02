from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch
import frappe

from onechat.calling import direct_agent as d, unified, ivr, agent, offers, reservations
from onechat.calling.graph import GraphError
from onechat.calling.runner import run_graph
from onechat.calling.simulator import simulate_graph
from onechat.tests.test_ivr_runner import Fake
from onechat.tests.test_unified_voice import node, edge
from onechat.tests.test_b07 import row, NOW, USER

OTHER="other@example.test"


def canvas():
    return {"nodes":[node("start","voice_call_trigger"),node("direct","voice_transfer_user",user=USER,timeout=5),
        node("end","voice_hangup",prompt="Not available")],
        "edges":[edge("start","direct"),edge("direct","end","no_answer")]}


def compile(g=None, allowed=True):
    return unified.compile_graph(g or canvas(),lambda _:True,lambda _:True,user_exists=lambda u:allowed and u==USER)


class TestDirectAgent(TestCase):
    def test_native_compiles_exclusive_agent(self):
        self.assertEqual(compile()["nodes"][0],{"id":"direct","type":"transfer_user","config":{"user":USER,"timeout":5}})

    def test_unknown_agent_rejected(self):
        with self.assertRaises(GraphError):compile(allowed=False)

    def test_cannot_inject_team_or_success_port(self):
        for change in ("team","success"):
            g=canvas()
            if change=="team":
                g["nodes"][1]["data"]["config"]["team"]="Support"
            else:
                g["edges"][1]["sourceHandle"]="completed"
            with self.assertRaises(GraphError):compile(g)

    def test_timeout_bounded(self):
        for bad in (0,121,"10",True):
            g=canvas();g["nodes"][1]["data"]["config"]["timeout"]=bad
            with self.assertRaises(GraphError):compile(g)

    def test_simulate_answer_and_fallback(self):
        for outcome,expected in (("completed","handed_off"),("no_answer","ended")):
            result=simulate_graph(compile(),[outcome],datetime.now(timezone.utc),lambda _:None,lambda _:True,lambda _:True)
            self.assertEqual(result["status"],expected)
        waiting=simulate_graph(compile(),[],datetime.now(timezone.utc),lambda _:None,lambda _:True,lambda _:True)
        self.assertEqual(waiting["options"],["completed","no_answer"])

    def test_only_named_agent_in_waiting_visibility(self):
        doc=row(queue_user=USER,queue_team=None)
        self.assertTrue(d.target_matches(doc,USER))
        self.assertFalse(d.target_matches(doc,OTHER))
        self.assertFalse(agent.visible(doc,OTHER))
        self.assertFalse(reservations.eligible_for_transfer(doc,OTHER))
        doc.status="Completed"
        self.assertTrue(d.target_matches(doc,OTHER))

    def test_team_queue_unrestricted_by_direct_target(self):
        doc=row(queue_user=None)
        self.assertTrue(d.target_matches(doc,OTHER))

    def test_direct_route_ignores_rotation_but_checks_availability(self):
        doc=row(queue_user=USER,queue_team=None)
        with patch.object(offers,"get_datetime",side_effect=lambda x:x),patch.object(reservations,"get_datetime",side_effect=lambda x:x),patch.object(d,"eligible",return_value=True),patch.object(offers,"rotating",return_value=True),patch.object(offers,"offered") as rotate:
            self.assertTrue(offers.may_answer(doc,USER,NOW))
            self.assertFalse(offers.may_answer(doc,OTHER,NOW))
            rotate.assert_not_called()
        with patch.object(offers,"get_datetime",side_effect=lambda x:x),patch.object(reservations,"get_datetime",side_effect=lambda x:x),patch.object(d,"eligible",return_value=False):
            self.assertFalse(offers.may_answer(doc,USER,NOW))

    def test_other_reservation_cannot_be_used(self):
        doc=row(queue_user=USER,queue_team=None,reservation_owner=OTHER,reservation_until=NOW+timedelta(seconds=10))
        with patch.object(offers,"get_datetime",side_effect=lambda x:x),patch.object(reservations,"get_datetime",side_effect=lambda x:x),patch.object(d,"eligible",return_value=True):
            self.assertFalse(offers.may_answer(doc,USER,NOW))

    def test_runtime_queues_only_selected_user(self):
        fake=Fake(claim=True)
        fake.queue_user=MagicMock(return_value=True)
        self.assertEqual(run_graph(compile(),fake,clock=fake.clock,sleep=fake.sleep),"handed_off")
        fake.queue_user.assert_called_once_with(USER,5)
        self.assertFalse(any(x[0]=="queue" for x in fake.events))

    def test_unavailable_direct_agent_follows_explicit_fallback(self):
        fake=Fake(claim=False)
        fake.queue_user=MagicMock(return_value=False)
        self.assertEqual(run_graph(compile(),fake,clock=fake.clock,sleep=fake.sleep),"ended")
        self.assertIn(("play","Not available"),fake.events)
        self.assertEqual(fake.now,0)

    def test_unanswered_direct_agent_does_not_broadcast(self):
        fake=Fake(claim=False)
        fake.queue_user=MagicMock(return_value=True)
        self.assertEqual(run_graph(compile(),fake,clock=fake.clock,sleep=fake.sleep),"ended")
        self.assertIn(("unqueue",),fake.events)
        self.assertFalse(any(x[0]=="queue" for x in fake.events))

    def test_locked_queue_persists_target_and_clears_team(self):
        doc=row(status="IVR",queue_user=None)
        transport=object.__new__(ivr.Transport);transport.name="call"
        with patch.object(ivr,"lock",return_value=doc),patch.object(d,"eligible",return_value=True),patch.object(ivr,"now_datetime",return_value=NOW),patch.object(reservations,"add_to_date",return_value=NOW+timedelta(seconds=5)),patch("onechat.calling.notify.incoming") as notice:
            self.assertTrue(transport.queue_user(USER,5))
            self.assertEqual(doc.queue_user,USER)
            self.assertIsNone(doc.queue_team)
            self.assertEqual(doc.status,"Queued")
            notice.assert_called_once_with(doc)

    def test_denied_queue_does_not_mutate(self):
        doc=row(status="IVR",queue_user=None)
        transport=object.__new__(ivr.Transport);transport.name="call"
        with patch.object(ivr,"lock",return_value=doc),patch.object(d,"eligible",return_value=False),patch("onechat.calling.notify.incoming") as notice:
            self.assertFalse(transport.queue_user(USER,5))
            self.assertEqual(doc.status,"IVR")
            self.assertIsNone(doc.queue_user)
            doc.save.assert_not_called()
            notice.assert_not_called()
