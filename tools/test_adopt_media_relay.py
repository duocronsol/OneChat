import unittest
import adopt_media_relay as adopt
class TestAdopt(unittest.TestCase):
    def test_shared_existing_relay(self):
        d=adopt.validate(dict(turn=["turn:relay.example:3478?transport=udp"],secret="a"*48),"frappe",["b","a","a"])
        self.assertEqual(d["mode"],"adopted")
        self.assertEqual(d["sites"],["a","b"])
    def test_invalid_external_config(self):
        for data in (None,{},dict(turn=["https://example"],secret="x"*48),dict(turn=["turn:relay.example","turn:relay.example"],secret="x"*48),dict(turn=["turn:relay.example"],secret="x"*48,stun=["file:///etc/passwd"])):
            with self.assertRaises(ValueError):adopt.validate(data,"frappe",["a"])
if __name__=="__main__":unittest.main()
