"""Synthetic signature and routing contract; no provider or media network."""
import hashlib,hmac,json,pathlib,sys,unittest
from types import SimpleNamespace as Row
from unittest.mock import Mock,patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import mobile_provider_callbacks as c
from onechat.calling.signaling import MAX_BODY

SECRET="test-only-secret"
def body(waba="456",phone="123",**kw):
    value={"metadata":{"phone_number_id":phone},"statuses":[{"type":"call","id":"wacid.fixture","status":"ACCEPTED","recipient_id":"12025550101","biz_opaque_callback_data":"a"*32}],**kw}
    return json.dumps({"object":"whatsapp_business_account","entry":[{"id":waba,"changes":[{"field":"calls","value":value}]}]}).encode()
def signature(raw):
    return "sha256="+hmac.new(SECRET.encode(),raw,hashlib.sha256).hexdigest()
class CallbackTests(unittest.TestCase):
    def test_exact_account_and_signed_event(self):
        raw=body()
        account=Row(name="workline",get_password=Mock(return_value=SECRET))
        with patch.object(c.provider,"ready",return_value=True),patch.object(c.frappe,"get_all",return_value=["workline"]) as accounts,patch.object(c.frappe,"get_doc",return_value=account),patch.object(c.provider,"route",return_value=True) as route:
            self.assertEqual(c.accept_signed(raw,signature(raw)),1)
            accounts.assert_called_once_with("OneChat Account",filters={"phone_id":"123","business_id":"456","channel":"WhatsApp","status":"Active"},pluck="name",limit_page_length=2)
            event=route.call_args.args[2]
            self.assertEqual(event.kind,"accepted")
            self.assertEqual(event.correlation,"a"*32)
            self.assertEqual(route.call_args.kwargs,{"business_id":"456"})
    def test_tampering_or_wrong_secret_is_never_routed(self):
        raw=body()
        account=Row(name="workline",get_password=Mock(return_value=SECRET))
        with patch.object(c.provider,"ready",return_value=True),patch.object(c.frappe,"get_all",return_value=["workline"]),patch.object(c.frappe,"get_doc",return_value=account),patch.object(c.provider,"route") as route:
            self.assertEqual(c.accept_signed(body(phone="999"),signature(raw)),0)
            self.assertEqual(c.accept_signed(raw,"sha256="+"0"*64),0)
            route.assert_not_called()
    def test_ambiguous_or_absent_account(self):
        raw=body()
        with patch.object(c.provider,"ready",return_value=True),patch.object(c.frappe,"get_all") as accounts,patch.object(c.frappe,"get_doc") as doc,patch.object(c.provider,"route") as route:
            for rows in ([],["a","b"]):
                accounts.return_value=rows
                self.assertEqual(c.accept_signed(raw,signature(raw)),0)
            doc.assert_not_called();route.assert_not_called()
    def test_invalid_envelope_and_body_limit(self):
        with patch.object(c.provider,"ready",return_value=True),patch.object(c.frappe,"get_all") as accounts:
            for raw in (None,b"{}",b"[]",b"x"*(MAX_BODY+1),b"{",body(waba="bad")):
                self.assertEqual(c.accept_signed(raw,"bad"),0)
            accounts.assert_not_called()
    def test_customer_initiated_call_not_consumed(self):
        raw=body(statuses=[],calls=[{"direction":"USER_INITIATED","id":"wacid.fixture","event":"connect"}])
        account=Row(name="workline",get_password=Mock(return_value=SECRET))
        with patch.object(c.provider,"ready",return_value=True),patch.object(c.frappe,"get_all",return_value=["workline"]),patch.object(c.frappe,"get_doc",return_value=account),patch.object(c.provider,"route") as route:
            self.assertEqual(c.accept_signed(raw,signature(raw)),0)
            route.assert_not_called()
if __name__=="__main__":unittest.main()
