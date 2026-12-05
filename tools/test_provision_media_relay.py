import unittest
import provision_media_relay as p
class TestProvision(unittest.TestCase):
    def test_hardened_config(self):
        text=p.config("8.8.8.8","a"*64)
        for v in ("use-auth-secret","no-cli","no-tcp-relay","no-multicast-peers","total-quota=128","min-port=49160","max-port=49359","denied-peer-ip=169.254.0.0-169.254.255.255"):
            self.assertIn(v,text)
        self.assertNotIn("no-auth",text)
    def test_input_validation(self):
        for ip in ("127.0.0.1","10.0.0.1","224.0.0.1","bad"):
            with self.assertRaises(ValueError):p.validate_ip(ip)
        for site in ("../a","a/b","x;rm"):
            with self.assertRaises(ValueError):p.valid_site(site)
        with self.assertRaises(ValueError):p.config("8.8.8.8","bad\n")
    def test_one_host_many_sites(self):
        m=p.manifest("8.8.8.8","a"*64,["b","a","a"],"frappe")
        self.assertEqual(m["sites"],["a","b"])
        self.assertEqual(len(m["turn"]),2)
    def test_local_host_guard(self):
        text=p.dropin("8.8.8.8",123)
        self.assertIn("--sport 49160:49359",text)
        self.assertIn("! --dport 49160:49359",text)
        self.assertIn("--uid-owner 123",text)
if __name__=="__main__":unittest.main()
