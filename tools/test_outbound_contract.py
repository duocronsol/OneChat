import sys,pathlib,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling.outbound_contract import permission,connect_payload,response_id
from onechat.calling.signaling import SignalError

def granted():
    return {"messaging_product":"whatsapp","permission":{"status":"temporary","expiration_time":200},"actions":[{"action_name":"start_call","can_perform_action":True,"limits":[{"current_usage":1,"max_allowed":100}]}]}

class TestOutbound(unittest.TestCase):
    def test_permission_and_provider_limits(self):
        self.assertTrue(permission(granted(),100)["can_call"])
        for status in ("no_permission","expired","denied","pending","granted"):
            value=granted();value["permission"]["status"]=status
            self.assertFalse(permission(value,100)["can_call"])
        self.assertFalse(permission(granted(),200)["can_call"])
        value=granted();value["actions"][0]["limits"][0]["current_usage"]=100
        self.assertFalse(permission(value,100)["can_call"])
        value=granted();value["actions"][0]["can_perform_action"]="true"
        self.assertFalse(permission(value,100)["can_call"])
    def test_meta_current_permission_schema(self):
        value=granted();value["permission"]={"status":"permanent"}
        self.assertTrue(permission(value,100)["can_call"])
        value["permission"]={"status":"temporary","expiration":200}
        self.assertTrue(permission(value,100)["can_call"])
        value["permission"]["expiration_time"]=300
        self.assertFalse(permission(value,100)["can_call"])
        value["permission"]={"status":"temporary"}
        self.assertFalse(permission(value,100)["can_call"])
        value["permission"]={"status":"no_permission"}
        value["actions"]=[{"action_name":"send_call_permission_request","can_perform_action":True}]
        self.assertTrue(permission(value,100)["can_request"])
        self.assertFalse(permission(value,100)["can_call"])
    def test_malformed_or_duplicate_permission_fails_closed(self):
        for value in (None,{},{"permission":{"status":"granted"}},[]):
            self.assertFalse(permission(value,100)["can_call"])
        value=granted();value["actions"]*=2
        self.assertFalse(permission(value,100)["can_call"])
    def test_valid_connect_offer_and_exact_destination(self):
        offer="v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\n"
        payload=connect_payload("15550001234",offer,"a"*32)
        self.assertEqual(payload["action"],"connect")
        self.assertEqual(payload["session"],{"sdp_type":"offer","sdp":offer})
        self.assertEqual(payload["to"],"15550001234")
        self.assertNotIn("call_id",payload)
        for number in ("+15550001234","123","BSUID.example",None):
            with self.assertRaises(SignalError):connect_payload(number,offer,"a"*32)
        with self.assertRaises(SignalError):connect_payload("15550001234",offer+"m=video 9 UDP/TLS/RTP/SAVPF 111","a"*32)
        with self.assertRaises(SignalError):connect_payload("15550001234",offer,"customer-name")
    def test_response_exactly_one_provider_id(self):
        self.assertEqual(response_id({"messaging_product":"whatsapp","calls":[{"id":"wacid.A"}]}),"wacid.A")
        for calls in ([],[{"id":"x"},{"id":"y"}],[{}]):
            with self.assertRaises(SignalError):response_id({"messaging_product":"whatsapp","calls":calls})

if __name__=="__main__":unittest.main()
