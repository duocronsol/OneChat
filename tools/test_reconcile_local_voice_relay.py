import unittest
import reconcile_local_voice_relay as r

class TestLocalVoiceRelay(unittest.TestCase):
    def test_scoped_exception_preserves_guard(self):
        guard, allow = r.rules("8.8.8.8",123,40000,40063)
        self.assertEqual(guard[-5:],["!","--dport","49160:49359","-j","REJECT"])
        self.assertEqual(allow[:6],["-o","lo","-s","8.8.8.8","-d","8.8.8.8"])
        self.assertIn("--uid-owner",allow)
        self.assertIn("49160:49359",allow)
        self.assertEqual(allow[-4:],["--dport","40000:40063","-j","ACCEPT"])
        drop=r.dropin(allow)
        self.assertIn("-C OUTPUT",drop)
        self.assertIn("-I OUTPUT 1",drop)
        self.assertNotIn("systemctl restart",drop)
    def test_invalid_ranges(self):
        for low,high in [(0,65535),(40064,40000),(40000,40300),(3478,3478),(49159,49160),(49160,49359),("4;rm",40063)]:
            with self.assertRaises(ValueError):r.validate_range(low,high)
    def test_invalid_ip_and_root_uid(self):
        for ip,uid in [("127.0.0.1",123),("8.8.8.8",0),("8.8.8.8","123")]:
            with self.assertRaises(ValueError):r.rules(ip,uid,40000,40063)
    def test_unit_name(self):
        self.assertTrue(r.UNIT.fullmatch("duocron-onechat-voice-portal.service"))
        self.assertFalse(r.UNIT.fullmatch("sshd.service"))
        self.assertFalse(r.UNIT.fullmatch("duocron-onechat-voice-x;bad.service"))

if __name__=="__main__":unittest.main()
