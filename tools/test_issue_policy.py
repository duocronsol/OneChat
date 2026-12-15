"""Standalone tests for strict issue routing and migration decision contract."""
import sys, unittest
from pathlib import Path
from datetime import datetime,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from onechat.inbox.issue_policy import Issue,decide,historical_issue,readable,alertable
NOW=datetime(2026,12,15,9)

class IssuePolicy(unittest.TestCase):
    def setUp(self):
        self.a=Issue("a","contact","account",NOW)
        self.b=Issue("b","contact","account",NOW,status="Pending")
        self.c=Issue("c","contact","account",NOW-timedelta(days=2),NOW-timedelta(days=1),"Resolved")
        self.foreign=Issue("foreign","other","account",NOW)
        self.other_account=Issue("other-account","contact","other",NOW)
        self.rows=[self.a,self.b,self.c,self.foreign,self.other_account]
    def test_single_active_auto_route(self):
        self.assertEqual(decide("contact","account",[self.a,self.foreign,self.other_account]).issue,"a")
    def test_multiple_active_ask(self):
        self.assertEqual(decide("contact","account",self.rows).action,"select")
    def test_explicit_selection(self):
        self.assertEqual(decide("contact","account",self.rows,explicit="b").issue,"b")
    def test_quoted_reply(self):
        self.assertEqual(decide("contact","account",self.rows,reply="a").issue,"a")
    def test_conflicting_selection_and_reply(self):
        self.assertEqual(decide("contact","account",self.rows,reply="a",explicit="b").action,"hold")
    def test_cross_contact_and_account_rejected(self):
        for key in ("foreign","other-account","missing"):
            self.assertEqual(decide("contact","account",self.rows,reply=key).action,"hold")
    def test_new_request_never_changes_existing_issue(self):
        self.assertEqual(decide("contact","account",self.rows,new=True).action,"create")
        self.assertEqual(decide("contact","account",self.rows,new=True,reply="a").action,"hold")
    def test_followup_to_resolved_creates_linked_issue(self):
        d=decide("contact","account",self.rows,reply="c")
        self.assertEqual((d.action,d.previous),("create","c"))
    def test_no_active_creates(self):
        self.assertEqual(decide("contact","account",[self.c]).action,"create")
    def test_historical_unique_interval(self):
        d=historical_issue("contact","account",NOW-timedelta(days=1,hours=1),self.rows)
        self.assertEqual(d.issue,"c")
    def test_historical_overlap_held(self):
        self.assertEqual(historical_issue("contact","account",NOW,self.rows).reason,"overlap")
    def test_historical_gap_and_missing_scope_held(self):
        self.assertEqual(historical_issue("contact","account",NOW-timedelta(hours=1),self.rows).reason,"no_interval")
        self.assertEqual(historical_issue("contact",None,NOW,self.rows).reason,"missing_scope")
    def test_agent_and_supervisor_permission_independent(self):
        fields=dict(registered=True,account_allowed=True,assigned="a",user="b")
        self.assertFalse(readable(**fields,supervisor=False))
        self.assertTrue(readable(**fields,supervisor=True))
        self.assertFalse(alertable(**fields))
        self.assertTrue(alertable(**{**fields,"user":"a"}))
    def test_review_and_account_deny(self):
        fields=dict(registered=True,account_allowed=True,assigned="a",user="a")
        self.assertFalse(readable(**fields,supervisor=False,review=True))
        self.assertTrue(readable(**fields,supervisor=True,review=True))
        self.assertFalse(alertable(**fields,review=True))
        self.assertFalse(readable(**{**fields,"account_allowed":False},supervisor=True))
    def test_unregistered_user_denied(self):
        self.assertFalse(readable(registered=False,account_allowed=True,assigned="a",user="a",supervisor=True))

if __name__=="__main__":unittest.main()
