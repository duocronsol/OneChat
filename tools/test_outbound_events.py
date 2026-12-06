import sys,pathlib,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling.outbound_events import parse,Event

class TestOutboundEvents(unittest.TestCase):
    def row(self,**kw):
        row={"id":"wacid.1","direction":"BUSINESS_INITIATED","to":"15550001234","event":"connect","biz_opaque_callback_data":"a"*32,"session":{"sdp_type":"answer","sdp":"v=0"}}
        row.update(kw);return row
    def test_business_connect_exact_correlation(self):
        self.assertEqual(parse({"calls":[self.row()]}),[Event("wacid.1","answer","15550001234","a"*32,"v=0")])
    def test_inbound_is_not_outbound(self):
        self.assertEqual(parse({"calls":[self.row(direction="USER_INITIATED")]}),[])
    def test_status_only_webhook(self):
        data={"statuses":[{"type":"call","id":"wacid.1","status":"ACCEPTED","recipient_id":"15550001234"}]}
        self.assertEqual(parse(data),[Event("wacid.1","accepted","15550001234")])
    def test_message_status_ignored(self):
        self.assertEqual(parse({"statuses":[{"type":"message","id":"wamid.1","status":"ACCEPTED"}]}),[])
    def test_failed_and_completed_terminal(self):
        self.assertEqual(parse({"calls":[self.row(event="terminate",status="Failed")]}),[Event("wacid.1","failed","15550001234","a"*32)])
        self.assertEqual(parse({"calls":[self.row(event="terminate",status="Completed")]}),[Event("wacid.1","ended","15550001234","a"*32)])
    def test_conflicting_destination_rejected(self):
        self.assertEqual(parse({"calls":[self.row(to_user_id="15550001235")]}),[])
    def test_wrong_answer_shape_and_bad_identity_rejected(self):
        for row in (self.row(id=" "),self.row(session={"sdp_type":"offer","sdp":"v=0"}),self.row(to="unknown"),self.row(session={"sdp_type":"answer","sdp":"not-sdp"})):
            self.assertEqual(parse({"calls":[row]}),[])
    def test_untrusted_opaque_value_not_exposed(self):
        self.assertEqual(parse({"calls":[self.row(biz_opaque_callback_data="person-name")]}),[Event("wacid.1","answer","15550001234","","v=0")])
        self.assertNotIn("v=0",repr(parse({"calls":[self.row()]})))
    def test_bad_callback_does_not_prevent_valid_other_call(self):
        self.assertEqual(len(parse({"calls":[None,self.row(id=None),self.row()]})),1)
if __name__=="__main__":unittest.main()
