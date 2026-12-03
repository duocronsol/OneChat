"""Pure stdlib tests for deployment reconciliation (no root or real credentials)."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("reconcile_voice", Path(__file__).with_name("reconcile_voice_service.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
SECRET = "a" * 48
SITE = "test.example"
ENV = f"ONECHAT_VOICE_SITE={SITE}\nONECHAT_VOICE_SECRET={SECRET}\nONECHAT_VOICE_LISTEN=127.0.0.1:8765\n"
URL = "http://127.0.0.1:8765"


class TestReconciliation(unittest.TestCase):
    def test_exact_site_and_endpoint(self):
        self.assertEqual(mod.parse_service_config(ENV, SITE), (URL, SECRET))

    def test_foreign_site_rejected(self):
        with self.assertRaises(ValueError):
            mod.parse_service_config(ENV, "other.example")

    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            mod.parse_service_config(ENV + "ONECHAT_VOICE_SECRET=" + SECRET, SITE)

    def test_external_endpoint_rejected(self):
        with self.assertRaises(ValueError):
            mod.parse_service_config(ENV.replace("127.0.0.1", "0.0.0.0"), SITE)

    def test_nonliteral_secret_rejected(self):
        with self.assertRaises(ValueError):
            mod.parse_service_config(ENV.replace(SECRET, "$(some_command)"), SITE)

    def test_invalid_port_rejected(self):
        with self.assertRaises(ValueError):
            mod.parse_service_config(ENV.replace("8765", "99999"), SITE)

    def test_ipv6_loopback(self):
        self.assertEqual(mod.parse_service_config(ENV.replace("127.0.0.1", "[::1]"), SITE)[0], "http://[::1]:8765")

    def test_preserve_site_settings(self):
        original = {"db_name": "test", "onechat_voice_emergency_stop": 1}
        result = mod.reconcile(original, URL, SECRET)
        self.assertEqual(result["db_name"], "test")
        self.assertEqual(result["onechat_voice_emergency_stop"], 1)
        self.assertNotIn("onechat_voice_secret", original)
        self.assertEqual(mod.reconcile(result, URL, SECRET), result)

    def test_never_rotate_or_overwrite(self):
        for initial in ({"onechat_voice_secret": "different"}, {"onechat_voice_url": "https://other.example"}):
            with self.assertRaises(ValueError):
                mod.reconcile(initial, URL, SECRET)

    def test_atomic_private_write_and_noop(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "site_config.json"
            path.write_text('{"db_name":"test"}')
            path.chmod(0o600)
            self.assertEqual(mod.site_config(path, URL, SECRET), "missing_configuration")
            self.assertEqual(json.loads(path.read_text()), {"db_name": "test"})
            self.assertEqual(mod.site_config(path, URL, SECRET, True), "configured")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads(path.read_text())["onechat_voice_secret"], SECRET)
            backups = list(Path(d).glob(".onechat-voice-before-*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].stat().st_mode & 0o777, 0o600)
            self.assertEqual(mod.site_config(path, URL, SECRET, True), "already_configured")
            self.assertEqual(len(list(Path(d).glob(".onechat-voice-before-*"))), 1)

    def test_reject_site_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            actual = Path(d) / "actual"
            actual.write_text("{}")
            actual.chmod(0o600)
            link = Path(d) / "site_config.json"
            link.symlink_to(actual)
            with self.assertRaises(OSError):
                mod.site_config(link, URL, SECRET, True)


if __name__ == "__main__":
    unittest.main()
