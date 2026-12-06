import unittest
from types import SimpleNamespace
from unittest.mock import patch, MagicMock
from onechat.calling import inbox_activity as a, reviews
import onechat.workspace as workspace


def row(**kw):
    return SimpleNamespace(**dict(dict(name="call",contact="customer",account="account",status="IVR",agent=None,queue_user=None,queue_team=None,creation="2026-12-03 10:00:00",started_at=None,accepted_at=None,ivr_first_prompt_at=None,first_agent_at=None,ended_at=None,ivr_trace='["greeting","menu","private",42]',handoff_count=0,transfer_count=0),**kw))


class TestInboxCallActivity(unittest.TestCase):
    def test_projection_is_typed_not_message_and_allowlisted(self):
        result=a.project(row(peer="private",call_id="private",ivr_frozen_graph="private"))
        self.assertEqual(result["kind"],"call")
        self.assertEqual(result["steps"],["greeting","menu"])
        self.assertNotIn("type",result)
        self.assertNotIn("message",result)
        self.assertNotIn("peer",result)
        self.assertNotIn("call_id",result)
        self.assertNotIn("ivr_frozen_graph",result)

    def test_safe_steps_rejects_malformed(self):
        for value in ("bad","{}",None,"42"):
            self.assertEqual(a.safe_steps(value),[])
        self.assertEqual(len(a.safe_steps('['+','.join(['"menu"']*150)+']')),100)

    def test_permission_and_account_preferences(self):
        prefs=SimpleNamespace(hidden=lambda:["hidden"],hidden_teams=lambda:["hidden-team"])
        items=[row(name="allowed"),row(name="denied"),row(name="hidden",account="hidden"),row(name="team",queue_team="hidden-team"),row(name="other",contact="other")]
        with patch.object(reviews,"pending_rows",return_value=[]),patch.object(workspace,"numbers",prefs,create=True),patch.object(a,"guard"),patch.object(a.visibility,"check") as check,patch.object(a.frappe.db,"table_exists",side_effect=lambda dt:dt==a.CALL),patch.object(a.frappe,"get_all",side_effect=[items,[]]),patch.object(a,"visible",side_effect=lambda item:item.name!="denied"):
            result=a.timeline("customer")
            check.assert_called_once_with("customer")
            self.assertEqual([r["name"] for r in result["rows"]],["allowed"])
            self.assertFalse(result["limited"])

    def test_active_rows_retained_before_history(self):
        prefs=SimpleNamespace(hidden=lambda:[],hidden_teams=lambda:[])
        with patch.object(reviews,"pending_rows",return_value=[]),patch.object(workspace,"numbers",prefs,create=True),patch.object(a,"guard"),patch.object(a.visibility,"check"),patch.object(a.frappe.db,"table_exists",side_effect=lambda dt:dt==a.CALL),patch.object(a.frappe,"get_all",side_effect=[[row(name="active")],[row(name=str(i),status="Completed",creation="2026-12-03 11:00:00") for i in range(101)]]),patch.object(a,"visible",return_value=True):
            result=a.timeline("customer")
            self.assertEqual(len(result["rows"]),100)
            self.assertIn("active",[r["name"] for r in result["rows"]])
            self.assertTrue(result["limited"])

    def test_unmigrated_site_returns_empty(self):
        with patch.object(a,"guard"),patch.object(a.visibility,"check"),patch.object(a.frappe.db,"table_exists",return_value=False),patch.object(a.frappe,"get_all") as query:
            self.assertEqual(a.timeline("customer"),{"rows":[],"limited":False})
            query.assert_not_called()
