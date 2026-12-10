"""Focused regressions for shared recovery on the outbound namespace."""
import pathlib,sys,unittest
from dataclasses import replace
from types import SimpleNamespace as Row
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import outbound_attended as a
from onechat.calling.attended import Intent
from onechat.calling.signaling import SignalError

class OutboundTransferTest(unittest.TestCase):
    def setUp(self):
        self.op=Intent("source","target","a"*64,"b"*32,"c"*32,"d"*64,"e"*64,200,"commit")
        self.doc=Row(name="f"*32,status="Held",attended_phase="commit",phone_id="123")
    def proof(self,action):
        return dict(epoch=self.op.epoch,candidate=self.op.candidate,revision=1,action=action,
            effect=self.op.effect(action)["effect"],held=action=="attended_abort",
            caller_connected=True,agent_connected=True,candidate_connected=False)
    def test_control_uses_original_outbound_media_key(self):
        with patch("onechat.calling.client.request_voice") as voice,patch.object(a.frappe,"local",Row(site="test.local")):
            a.call(self.doc,self.op,"attended_status")
            voice.assert_called_once_with("test.local","123","out-"+self.doc.name,"attended_status",None,mobile=self.op.fields())
    def test_late_commit_reconciled_without_redial(self):
        self.doc.attended_phase="abort"
        with patch.object(a,"schema",return_value=True),patch.object(a,"lock_parties",return_value=(self.doc,replace(self.op,phase="abort"))),patch.object(a,"call",return_value=self.proof("attended_commit")),patch.object(a,"can_publish",return_value=True),patch.object(a,"publish") as publish:
            a.recover(self.doc.name)
            publish.assert_called_once_with(self.doc,replace(self.op,phase="abort"))
    def test_revocation_after_commit_closes_original(self):
        with patch.object(a,"schema",return_value=True),patch.object(a,"lock_parties",return_value=(self.doc,self.op)),patch.object(a,"call",return_value=self.proof("attended_commit")),patch.object(a,"can_publish",return_value=False),patch.object(a,"publish") as publish,patch.object(a,"fail_committed") as fail:
            a.recover(self.doc.name);publish.assert_not_called();fail.assert_called_once()
    def test_no_release_on_timeout(self):
        self.doc.attended_phase="abort"
        with patch.object(a,"schema",return_value=True),patch.object(a,"lock_parties",return_value=(self.doc,replace(self.op,phase="abort"))),patch.object(a,"call",side_effect=SignalError("timeout")),patch.object(a,"save") as save,patch.object(a,"fail_committed") as fail:
            a.recover(self.doc.name);save.assert_not_called();fail.assert_not_called()
    def test_explicit_missing_parent_closes_provider(self):
        self.doc.attended_phase="abort"
        absent=dict(present=False,bound=False,matching=False)
        with patch.object(a,"schema",return_value=True),patch.object(a,"lock_parties",return_value=(self.doc,replace(self.op,phase="abort"))),patch.object(a,"call",side_effect=[SignalError("missing"),absent,absent]),patch.object(a,"save") as save,patch.object(a,"fail_committed") as fail:
            a.recover(self.doc.name);save.assert_not_called();fail.assert_called_once()
    def test_closing_parent_keeps_target_reserved_until_media_closed(self):
        self.doc.status="Closing";self.doc.media_closed=0
        with patch.object(a,"schema",return_value=True),patch.object(a,"lock_parties",return_value=(self.doc,self.op)),patch.object(a,"save") as save,patch.object(a,"notify"):
            a.recover(self.doc.name);save.assert_not_called()
            self.doc.media_closed=1;a.recover(self.doc.name)
            self.assertEqual(save.call_args.args[1].phase,"cancelled")
if __name__=="__main__":unittest.main()
