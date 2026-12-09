import json
import tempfile
import unittest
from pathlib import Path
import configure_voice_queues as q


class TestVoiceQueueConfiguration(unittest.TestCase):
    def test_preserve_other_workers(self):
        current = {"workers": {"reports": {"timeout": 100}}, "unrelated": 7}
        proposed = q.plan(current, "register")
        self.assertEqual(proposed["workers"]["reports"], current["workers"]["reports"])
        self.assertEqual(proposed["unrelated"], 7)
        self.assertNotIn("onechat_voice_prepare", current["workers"])
        self.assertEqual(q.plan(proposed, "register"), proposed)

    def test_explicit_scaling_preserves_timeouts_and_existing_custom_counts(self):
        initial=q.plan({},"register")
        scaled=q.plan(initial,"register",prepare=2,ivr=4)
        self.assertEqual(scaled["workers"]["onechat_voice_prepare"],{"timeout":60,"background_workers":2})
        self.assertEqual(scaled["workers"]["onechat_voice_ivr"],{"timeout":240,"background_workers":4})
        self.assertEqual(q.plan(scaled,"register"),scaled)
        for invalid in (0,17,True,"4"):
            with self.assertRaises(ValueError):q.plan(initial,"register",ivr=invalid)
        with self.assertRaises(ValueError):q.plan(initial,"enable",prepare=2)

    def test_mobile_registration_is_explicit_and_preserves_existing(self):
        self.assertNotIn("onechat_voice_mobile",q.plan({},"register")["workers"])
        value=q.plan({},"register",mobile=3)
        self.assertEqual(value["workers"]["onechat_voice_mobile"],{"timeout":150,"background_workers":3})
        self.assertEqual(value["workers"]["onechat_voice_mobile_dispatch"],{"timeout":150,"background_workers":3})
        self.assertEqual(q.plan(value,"register"),value)
        with self.assertRaises(ValueError):q.plan({},"enable",mobile=2)

    def test_conflicting_queue_refused(self):
        with self.assertRaises(ValueError):
            q.plan({"workers": {"onechat_voice_prepare": {"timeout": 5}}}, "register")

    def test_site_activation_is_separate(self):
        config = {"db_name": "test"}
        enabled = q.plan(config, "enable")
        self.assertEqual(enabled[q.FLAG], 1)
        self.assertEqual(q.plan(enabled, "disable")[q.FLAG], 0)
        self.assertEqual(enabled["db_name"], config["db_name"])

    def test_dryrun_and_private_backup(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "site_config.json"
            path.write_text(json.dumps({"unrelated": True}))
            path.chmod(0o600)
            self.assertEqual(q.apply_config(path, "enable"), "change_required")
            self.assertEqual(len(list(Path(d).iterdir())), 1)
            self.assertEqual(q.apply_config(path, "enable", True), "configured")
            self.assertEqual(json.loads(path.read_text())[q.FLAG], 1)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            backups = list(Path(d).glob(".onechat-queues-before-*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(json.loads(backups[0].read_text()), {"unrelated": True})
            self.assertEqual(backups[0].stat().st_mode & 0o777, 0o600)
            self.assertEqual(q.apply_config(path, "enable", True), "already_configured")

    def test_reject_public_or_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "config.json"
            path.write_text("{}")
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                q.apply_config(path, "register")
            path.chmod(0o600)
            link = Path(d) / "link"
            link.symlink_to(path)
            with self.assertRaises(OSError):
                q.apply_config(link, "register")


if __name__ == "__main__":
    unittest.main()
