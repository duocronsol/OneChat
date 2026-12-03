import json
import pathlib
import sys
import types
import unittest
from unittest.mock import MagicMock, patch
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.workspace import push_validation as v

def subscription():
    public=ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)
    return {"endpoint":"https://fcm.googleapis.com/fcm/send/example","keys":{"p256dh":v.encode(public),"auth":v.encode(b"a"*16)}}

class TestValidation(unittest.TestCase):
    def test_valid(self):
        data=subscription()
        key, result=v.validate(data)
        self.assertEqual(len(key),64)
        self.assertEqual(data,result)
    def test_bad_urls(self):
        for url in ("http://fcm.googleapis.com/a","https://fcm.googleapis.com.evil.test/a","https://user@fcm.googleapis.com/a","https://127.0.0.1/a","https://fcm.googleapis.com:8443/a","https://fcm.googleapis.com/a?secret=1","https://fcm.googleapis.com/a/../b"):
            with self.assertRaises(ValueError):v.endpoint_id(url)
    def test_invalid_keys(self):
        for key,value in (("auth","a"),("p256dh",v.encode(b"x"*65)),("auth",v.encode(b"a"*16)+"=")):
            data=subscription();data["keys"][key]=value
            with self.assertRaises(ValueError):v.validate(data)
    def test_installed_vapid_key_loader(self):
        from py_vapid import Vapid02
        private=ec.generate_private_key(ec.SECP256R1())
        raw=v.encode(private.private_numbers().private_value.to_bytes(32,"big"))
        restored=Vapid02.from_raw(raw.encode("ascii"))
        self.assertEqual(restored.private_key.private_numbers().private_value,
                         private.private_numbers().private_value)

    def test_no_extra_data(self):
        data=subscription();data["customer"]="private";data["keys"]["extra"]="private"
        self.assertNotIn("customer",v.validate(data)[1])

if __name__=="__main__":unittest.main()
