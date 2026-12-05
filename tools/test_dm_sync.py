import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.collaboration.dm_sync import current_consents,bindings
class ConsentTest(unittest.TestCase):
    def test_both_eligible_and_binding_matches(self):
        current={"a":[3,0],"b":[4,0]}
        self.assertEqual(current_consents({"a":[3,0]},current),{"a":[3,0]})
        self.assertEqual(current_consents(current,current),current)
        self.assertEqual(current_consents({"a":[3,0]},{"a":[4,0],"b":[4,0]}),{})
        self.assertEqual(current_consents({"a":[3,0]},{"a":[3,0],"b":None}),{})
        self.assertEqual(current_consents(current,{"a":[3,1],"b":[4,0]}),{})
        self.assertEqual(current_consents(current,{"a":[3,0]}),{})
    def test_invalid_stored_json(self):
        for value in ("bad","[]","null",None):self.assertEqual(bindings(value),{})
        self.assertEqual(bindings('{"a":[2,0]}'),{"a":[2,0]})
if __name__=="__main__":unittest.main()
