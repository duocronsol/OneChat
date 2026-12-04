import pathlib
import sys
import unittest
from datetime import datetime, timedelta
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import session_state as s

class Lifecycle(unittest.TestCase):
    now = datetime(2026,12,4,8)
    def step(self,status,action,role,deadline=None):
        return s.advance(status,action,role,self.now,deadline)
    def test_accept_is_not_connected(self):
        changes=self.step("Ringing","accept","callee")
        self.assertEqual(changes["status"],"Connecting")
        self.assertNotIn("connected_at",changes)
        self.assertEqual(changes["deadline"],self.now+timedelta(seconds=25))
        self.assertEqual(self.step("Connecting","media_connected","service")["connected_at"],self.now)
    def test_wrong_actor_denied(self):
        for status,action,role in [("Ringing","accept","caller"),("Ringing","cancel","callee"),("Connecting","media_connected","caller"),("Connected","media_failed","callee")]:
            with self.assertRaises(s.StateError): self.step(status,action,role)
    def test_expired_invite_cannot_be_answered(self):
        for status,action,role,outcome in [("Ringing","accept","callee","Missed"),("Connecting","media_connected","service","Failed")]:
            changes=self.step(status,action,role,self.now)
            self.assertEqual(changes,{"status":outcome,"deadline":None,"ended_at":self.now})
    def test_final_state_immutable(self):
        for status in s.FINAL:
            self.assertEqual(self.step(status,"media_connected","service"),{})
    def test_expiry_early_noop(self):
        self.assertEqual(self.step("Ringing","expire","service",self.now+timedelta(seconds=1)),{})
    def test_peer_terminal_outcomes(self):
        for status,action,role,outcome in [("Ringing","reject","callee","Rejected"),("Ringing","cancel","caller","Cancelled"),("Connecting","hangup","callee","Cancelled"),("Connected","hangup","caller","Completed"),("Connected","media_failed","service","Failed")]:
            self.assertEqual(self.step(status,action,role)["status"],outcome)

if __name__=="__main__": unittest.main()
