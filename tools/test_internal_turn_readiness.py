"""Pure TURN configuration and short-lived probe tests."""
import pathlib
import sys
import unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import turn
class TestTurn(unittest.TestCase):
    def test_invalid_ports_and_duplicate_urls(self):
        self.assertEqual(turn.relay_urls(["turn:a.example:0","turn:a.example:65536","turn:a.example:3478","turn:a.example:3478"]),["turn:a.example:3478"])
    def test_missing_config_fails_closed(self):
        for urls,secret in ((None,"x"*32),(["https://example.org"],"x"*32),(["turn:example.org"],"short")):
            self.assertFalse(turn.relay_configured(urls,secret))
            self.assertEqual(turn.probe_servers(urls,secret,"user"),[])
    def test_probe_lifetime_and_no_static_secret_or_identity(self):
        secret="x"*32
        config=["turn:relay.example.org:3478"]
        probe=turn.probe_servers(config,secret,"agent@example.invalid",now=100)[0]
        call=turn.ice_servers([],config,secret,"agent@example.invalid",now=100)[0]
        self.assertTrue(probe["username"].startswith("220:"))
        self.assertTrue(call["username"].startswith("7600:"))
        self.assertNotEqual(probe["credential"],call["credential"])
        self.assertNotIn(secret,str(probe))
        self.assertNotIn("agent@example.invalid",str(probe))
    def test_unsupported_credential_lifetime_rejected(self):
        with self.assertRaises(ValueError):
            turn.ice_servers([],["turn:relay.example.org"],"x"*32,"user",ttl=999999)
if __name__=="__main__": unittest.main()
