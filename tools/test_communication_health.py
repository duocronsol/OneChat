import pathlib
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

root = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
frappe = types.ModuleType("frappe")
frappe.whitelist = lambda **kw: lambda f: f
frappe.session = types.SimpleNamespace(user="test-agent")
frappe.publish_realtime = MagicMock()
def reject(message):
    raise ValueError(message)
frappe.throw = reject
session = types.ModuleType("onechat.workspace.session")
session.require_app_user = MagicMock()
jobs = types.ModuleType("frappe.utils.background_jobs")
jobs.get_redis_connection_without_auth = MagicMock()
with patch.dict(sys.modules, {"frappe":frappe, "frappe.utils.background_jobs":jobs,
                              "onechat.workspace.session":session}):
    from onechat.workspace import communication_health as h

class TestHealth(unittest.TestCase):
    def setUp(self):
        frappe.publish_realtime.reset_mock()
        session.require_app_user.reset_mock()
        session.require_app_user.side_effect = None
        self.modules = patch.dict(sys.modules, {"frappe":frappe,
            "frappe.utils.background_jobs":jobs,"onechat.workspace.session":session})
        self.modules.start()
        self.addCleanup(self.modules.stop)

    def test_probe_is_private(self):
        self.assertEqual(h.probe("a"*32),{"accepted":True})
        frappe.publish_realtime.assert_called_once_with(h.EVENT,{"nonce":"a"*32},
            user="test-agent",after_commit=False)

    def test_invalid_nonce_never_publishes(self):
        for nonce in ("", "a"*33, "customer content", None):
            with self.assertRaises(ValueError):
                h.probe(nonce)
        frappe.publish_realtime.assert_not_called()

    def test_permission_required(self):
        session.require_app_user.side_effect = PermissionError
        with self.assertRaises(PermissionError):h.probe("a"*32)
        with self.assertRaises(PermissionError):h.status()
        frappe.publish_realtime.assert_not_called()

    def test_subscriber_and_redis_checks(self):
        redis=MagicMock()
        jobs.get_redis_connection_without_auth.return_value=redis
        redis.ping.return_value=True
        for n,expected in ((0,"absent"),(1,"present")):
            redis.pubsub_numsub.return_value=[(b"events",n)]
            self.assertEqual(h.status(),{"redis":"reachable",
                "realtime_subscriber":expected,"background_push":"not_configured"})

    def test_errors_do_not_expose_details(self):
        with patch.object(jobs,"get_redis_connection_without_auth",side_effect=RuntimeError("secret")):
            self.assertEqual(h.infrastructure(),{"redis":"unavailable","realtime_subscriber":"unknown"})

if __name__=="__main__":unittest.main()
