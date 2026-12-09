"""Existing signature boundary routes private and ordinary callbacks once."""
import pathlib,sys,unittest
from unittest.mock import patch,Mock
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import ledger,outbound_attempts as outbound,mobile_provider as private

def value():
    return {"metadata":{"phone_number_id":"123"},"statuses":[
        {"type":"call","id":"wacid.private","status":"ACCEPTED","biz_opaque_callback_data":"a"*32},
        {"type":"call","id":"wacid.ordinary","status":"RINGING"}]}
class RouterTests(unittest.TestCase):
    def test_private_event_never_reaches_customer_outbound(self):
        with patch.object(outbound,"ready",return_value=True),patch.object(private,"ready",return_value=True),patch.object(private,"route",side_effect=[True,False]) as route,patch.object(outbound,"record") as record:
            outbound.record_change("a","123",value(),verified_business_id="456")
            self.assertEqual(route.call_count,2)
            self.assertEqual(record.call_count,1)
            self.assertEqual(record.call_args.args[2].call_id,"wacid.ordinary")
    def test_without_private_schema_preserves_ordinary(self):
        with patch.object(outbound,"ready",return_value=True),patch.object(private,"ready",return_value=False),patch.object(private,"route") as route,patch.object(outbound,"record") as record:
            outbound.record_change("a","123",value(),verified_business_id="456")
            route.assert_not_called();self.assertEqual(record.call_count,2)
    def test_without_verified_scope_no_private_lookup(self):
        with patch.object(outbound,"ready",return_value=True),patch.object(private,"ready") as ready,patch.object(private,"route") as route,patch.object(outbound,"record") as record:
            outbound.record_change("a","123",value())
            ready.assert_not_called();route.assert_not_called();self.assertEqual(record.call_count,2)
    def test_verified_signature_boundary_supplies_business_id(self):
        account=Mock(name="fixture");account.name="a"
        with patch.object(ledger.frappe,"get_all",return_value=["a"]),patch.object(ledger.frappe,"get_doc",return_value=account),patch.object(ledger,"verify_account_signature",return_value=True),patch.object(outbound,"record_change") as route:
            ledger.accept_change(value(),"456",b"{}", "sha256=fixture")
            route.assert_called_once_with("a","123",value(),verified_business_id="456")
    def test_invalid_signature_never_reaches_router(self):
        account=Mock();account.name="a"
        with patch.object(ledger.frappe,"get_all",return_value=["a"]),patch.object(ledger.frappe,"get_doc",return_value=account),patch.object(ledger,"verify_account_signature",return_value=False),patch.object(outbound,"record_change") as route:
            ledger.accept_change(value(),"456",b"{}", "sha256=invalid")
            route.assert_not_called()
if __name__=="__main__":unittest.main()
