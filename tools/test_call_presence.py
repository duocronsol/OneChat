import sys,pathlib,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling.call_presence import parse_flag,presence,merge_detail
class TestPresence(unittest.TestCase):
    def test_busy_takes_priority(self):
        self.assertEqual(presence("Available",True,True),"Busy")
        self.assertEqual(presence("Away",False,True),"Busy")
    def test_dnd_is_independent(self):
        self.assertEqual(presence("Available",True,False),"Do not disturb")
        self.assertEqual(presence("Away",True,False),"Do not disturb")
        self.assertEqual(presence("Available",False,False),"Available")
        self.assertEqual(presence(None,False,False),"Away")
    def test_detail_deterministic_priority(self):
        states={}
        for detail in ("Connecting","Ringing","On hold","On call","Ringing"):
            merge_detail(states,"agent",detail)
        merge_detail(states,None,"On call")
        merge_detail(states,"other","unknown")
        self.assertEqual(states,{"agent":"On call"})
    def test_strict_flags(self):
        for v in (1,True,"1","True"):self.assertTrue(parse_flag(v))
        for v in (0,False,"0","False"):self.assertFalse(parse_flag(v))
        for v in (None,1.0,2,{},[],"yes"):
            with self.assertRaises(ValueError):parse_flag(v)
if __name__=="__main__":unittest.main()
