"""Focused isolated tests for the extension dial plan and lifecycle invalidation."""
import pathlib
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
frappe = types.ModuleType("frappe")
frappe._ = lambda s:s
frappe.whitelist = lambda **kw: lambda f:f
frappe.throw = MagicMock(side_effect=ValueError)
frappe.publish_realtime = MagicMock()
agent = types.ModuleType("onechat.calling.agent")
agent.visible = MagicMock()
visibility = types.ModuleType("onechat.inbox.visibility")
visibility.app_users = lambda: ["old", "new", "denied", "new"]
session = types.ModuleType("onechat.workspace.session")
session.can_use_app = lambda u: u != "denied"
modules={"frappe":frappe,"onechat.calling.agent":agent,
         "onechat.inbox.visibility":visibility,"onechat.workspace.session":session}
with patch.dict(sys.modules, modules):
    from onechat.calling import extensions, activity_events

class TestDialPlan(unittest.TestCase):
    def test_unique_candidate_sequence_and_range(self):
        numbers=list(extensions.candidates("agent@example.invalid"))
        self.assertEqual(len(numbers),7000)
        self.assertEqual(len(set(numbers)),7000)
        self.assertEqual(numbers,list(extensions.candidates("agent@example.invalid")))
        self.assertTrue(all(extensions.PATTERN.fullmatch(n) for n in numbers))
    def test_invalid_number(self):
        for n in ("1999","9000","20000"," 2000","2e03",2000,None):
            with self.assertRaises(ValueError):extensions.validate_number(n)
        self.assertEqual(extensions.validate_number("2000"),"2000")

class TestActivity(unittest.TestCase):
    def setUp(self):
        self.patch=patch.dict(sys.modules,modules);self.patch.start();self.addCleanup(self.patch.stop)
        frappe.publish_realtime.reset_mock()
    def test_advisory_only_for_authorized_old_and_new_audience(self):
        old={"status":"Queued"}
        new={"status":"Connected"}
        agent.visible.side_effect=lambda doc,u: (doc is old and u=="old") or (doc is new and u=="new")
        activity_events.invalidate(new,old)
        self.assertEqual(frappe.publish_realtime.call_count,2)
        for call in frappe.publish_realtime.call_args_list:
            self.assertEqual(call.args,("onechat_call_activity",{}))
            self.assertTrue(call.kwargs["after_commit"])
        self.assertEqual({c.kwargs["user"] for c in frappe.publish_realtime.call_args_list},{"old","new"})
    def test_noop_update(self):
        activity_events.invalidate({"status":"Queued"},{"status":"Queued"})
        frappe.publish_realtime.assert_not_called()
    def test_advisory_failure_nonfatal(self):
        agent.visible.side_effect=RuntimeError
        activity_events.invalidate({"status":"IVR"})
        frappe.publish_realtime.assert_not_called()

if __name__=="__main__":unittest.main()
