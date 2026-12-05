import pathlib,sys,unittest
from types import SimpleNamespace
from unittest.mock import patch,Mock
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.collaboration import mirror_worker as w,mirror_transport as t,mirror_window as v

class WindowTest(unittest.TestCase):
    def test_signed_timestamp_window_uses_original_time(self):
        n=100000
        self.assertEqual(v.stamp(str(n),n),n)
        self.assertIsNone(v.stamp(str(n+1),n))
        self.assertIsNone(v.stamp(str(n-v.WINDOW+v.MARGIN),n))
        self.assertIsNone(v.stamp(n,n))
        self.assertIsNone(v.stamp("1.5",n))
        cache=Mock()
        cache.get_value.return_value=None
        message={"from":"12025550101","type":"text","id":"wamid.fixture","timestamp":str(n-30)}
        with patch.object(v.frappe,"cache",return_value=cache):
            v.observe("account",message,n)
            cache.set_value.assert_called_once_with(v.key("account","12025550101"),n-30,expires_in_sec=v.WINDOW-30)
            cache.get_value.return_value=n-30
            self.assertTrue(v.open_window("account","12025550101",n))
            self.assertFalse(v.open_window("account","12025550101",n+v.WINDOW-30))
            v.observe("account",message,n+100)
            self.assertEqual(cache.set_value.call_count,1)
            cache.get_value.return_value=n+1
            self.assertFalse(v.open_window("account","12025550101",n))

class WorkerTest(unittest.TestCase):
    def account(self):
        return SimpleNamespace(name="a",status="Active",channel="WhatsApp",url="https://graph.facebook.com",version="v23.0",phone_id="123")
    def test_closed_release_gate_never_dispatches_or_filters(self):
        value={"messages":[{"id":"fixture"}]}
        with patch("requests.post") as post:
            self.assertEqual(w.send(self.account(),{}),("Failed",None))
            self.assertEqual(w.preflight("fixture"),"disabled")
            self.assertEqual(w.dispatch("fixture",reserve_quota=lambda *_:True),"disabled")
            self.assertIs(t.process_change(value,"a",b"fixture","sig")[0],value)
            post.assert_not_called()
    def test_adapter_sanitizes_unknown_outcomes_and_pins_graph(self):
        with patch.object(t,"enabled",return_value=True),patch.object(w,"account_approved",return_value=True),patch("onechat.whatsapp.accounts.token",return_value="synthetic"),patch("requests.post") as post:
            post.return_value.status_code=200
            post.return_value.json.return_value={"messages":[{"id":"wamid.fixture"}]}
            self.assertEqual(w.send(self.account(),{}),("Submitted","wamid.fixture"))
            self.assertEqual(post.call_args.args[0],"https://graph.facebook.com/v23.0/123/messages")
            self.assertFalse(post.call_args.kwargs["allow_redirects"])
            post.return_value.status_code=429
            self.assertEqual(w.send(self.account(),{}),("Unknown",None))
            post.side_effect=TimeoutError("private")
            self.assertEqual(w.send(self.account(),{}),("Unknown",None))
            wrong=self.account();wrong.phone_id="123/other"
            self.assertEqual(w.send(wrong,{}),("Failed",None))
if __name__=="__main__":unittest.main()
