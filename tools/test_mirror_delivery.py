import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.collaboration.mirror_delivery import delivery_key,provider_key,receipt_state
class DeliveryTest(unittest.TestCase):
    def test_idempotency_scope(self):
        k=delivery_key("thread","event","recipient",1)
        self.assertEqual(k,delivery_key("thread","event","recipient",1))
        for args in (("other","event","recipient",1),("thread","other","recipient",1),("thread","event","other",1),("thread","event","recipient",2)):
            self.assertNotEqual(k,delivery_key(*args))
        self.assertNotEqual(provider_key("a","wamid.x"),provider_key("b","wamid.x"))
    def test_receipts_monotonic(self):
        for state,receipt,result in (("Submitted","delivered","Delivered"),("Delivered","sent","Delivered"),("Read","delivered","Read"),("Read","failed","Read"),("Submitted","failed","Failed"),("Failed","read","Read"),("Unknown","sent","Unknown"),("Cancelled","read","Cancelled"),("Planned","delivered","Planned")):
            self.assertEqual(receipt_state(state,receipt),result)
    def test_invalid_provider_ids(self):
        for x in ("",None,42,"x"*513):
            with self.assertRaises(ValueError):provider_key("a",x)
if __name__=="__main__":unittest.main()
