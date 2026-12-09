"""Original inbound media key binding. No network or database writes."""
import pathlib,sys,unittest
from types import SimpleNamespace as Row
from unittest.mock import Mock,patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import mobile_media as m,ledger,mobile_race_store as store
from onechat.calling.signaling import SignalError
import frappe

class MediaIdentityTests(unittest.TestCase):
    def test_same_provider_session_as_normal_inbound(self):
        call_id="wacid.synthetic";parent=ledger.call_key("workline",call_id)
        row=Row(account="workline",phone_id="123",media_call_id=call_id)
        current=Row(account="workline",phone_id="123",call_id=call_id)
        with patch.object(frappe,"local",Row(site="fixture.local")),patch.object(store,"ready",return_value=True),patch.object(frappe,"db",Row(get_value=Mock(side_effect=[row,current]))),patch("onechat.calling.client.request_voice",return_value={"ok":True}) as request:
            self.assertEqual(m.call("fixture.local","123",parent,"mobile_status",{"epoch":"a"*32}),{"ok":True})
            request.assert_called_once_with("fixture.local","123",call_id,"mobile_status",None,mobile={"epoch":"a"*32})
    def test_scope_and_remap_denied(self):
        parent=ledger.call_key("workline","wacid.synthetic")
        row=Row(account="workline",phone_id="123",media_call_id="wacid.synthetic")
        wrong=Row(account="workline",phone_id="123",call_id="wacid.other")
        with patch.object(frappe,"local",Row(site="fixture.local")),patch.object(store,"ready",return_value=True),patch.object(frappe,"db",Row(get_value=Mock(side_effect=[row,row,wrong]))):
            with self.assertRaises(SignalError):m.session_identity("other.local","123",parent)
            with self.assertRaises(SignalError):m.session_identity("fixture.local","999",parent)
            with self.assertRaises(SignalError):m.session_identity("fixture.local","123",parent)
    def test_terminal_parent_missing_uses_immutable_key_only(self):
        row=Row(account="workline",phone_id="123",media_call_id="wacid.synthetic")
        parent=ledger.call_key(row.account,row.media_call_id)
        with patch.object(frappe,"local",Row(site="fixture.local")),patch.object(store,"ready",return_value=True),patch.object(frappe,"db",Row(get_value=Mock(side_effect=[row,None,row]))):
            self.assertEqual(m.session_identity("fixture.local","123",parent),row.media_call_id)
            with self.assertRaises(SignalError):m.session_identity("fixture.local","123","wrong-parent")
if __name__=="__main__":unittest.main()
