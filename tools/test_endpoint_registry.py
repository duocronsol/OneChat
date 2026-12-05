import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.collaboration.endpoint_registry import normalize,flag,revision,masked,key,project
from types import SimpleNamespace
class RegistryTest(unittest.TestCase):
    def test_number_validation(self):
        self.assertEqual(normalize(" +971501234567 "),"+971501234567")
        for n in ("0501234567","+01234567","+1","+1234567890123456",1,None,"+971 50 1234567"):
            with self.assertRaises(ValueError):normalize(n)
    def test_flag_and_revision(self):
        for f in (1,True,"1","True"):self.assertTrue(flag(f))
        for f in (0,False,"0","False"):self.assertFalse(flag(f))
        for f in ("yes",None,2,1.0):
            with self.assertRaises(ValueError):flag(f)
        for r in (-1,True,1.0,"-1","x",2147483647):
            with self.assertRaises(ValueError):revision(r)
    def test_projection(self):
        row=SimpleNamespace(sender="+971501234567",state="Pending",revision=1,message_requested=1,call_requested=0,call_preference="parallel")
        d=project(row,"account")
        self.assertFalse(d["verified"]);self.assertEqual(d["number"],"•••• 4567")
        self.assertNotIn(row.sender,str(d))
        self.assertEqual(masked(""),"")
        self.assertFalse(project(None,"account")["verified"])
    def test_account_and_user_key(self):
        self.assertNotEqual(key("a","b"),key("b","a"))
        self.assertNotEqual(key("a","b"),key("a","c"))
if __name__=="__main__":unittest.main()
