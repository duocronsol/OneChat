"""Rollback-only site verification of missed-call review and unread union."""
import hashlib
import secrets
from unittest.mock import patch

import frappe
from frappe.utils import now_datetime
from onechat.calling import reviews, inbox_activity
from onechat.inbox import conversations, activity
from onechat.calling.agent import visible
from onechat.workspace.session import can_use_app

def execute():
    assert frappe.session.user == "Administrator"
    existing = frappe.get_all("OneChat Voice Call", filters={"contact":["is","set"]},
        fields=["contact","account","phone_id"],limit_page_length=1)
    assert existing
    row=existing[0]
    name=hashlib.sha256(secrets.token_bytes(32)).hexdigest()
    now=now_datetime()
    unread=frappe.db.get_value("OneChat Contact",row.contact,"unread_count")
    def count():
        return next((int(r.missed_call_count) for r in conversations.conversations(limit=1000)
                     if r.name==row.contact),0)
    base=count()
    try:
        # Internal synthetic ledger record, not a real incoming call. Bypass
        # business hooks and roll back the entire verification.
        doc=frappe.get_doc({"doctype":"OneChat Voice Call","name":name,"call_key":name,
            "call_id":"synthetic-"+name,"phone_id":row.phone_id,"peer":"synthetic",
            "contact":row.contact,"account":row.account,"status":"Missed",
            "started_at":now,"ended_at":now})
        doc.db_insert()
        assert count()==base+1
        assert any(r.name==row.contact for r in conversations.conversations(view="unread",limit=1000))
        assert any(r.name==row.contact for r in conversations.conversations(activity="missed",limit=1000))
        assert any(r["name"]==name and r["unreviewed"] for r in inbox_activity.timeline(row.contact)["rows"])
        counts=conversations.counts()
        assert counts["unread"]==len(conversations.conversations(view="unread",limit=1000))
        with patch.object(activity.numbers,"hidden",return_value=[row.account]):
            assert all(r.name!=row.contact or int(r.missed_call_count)<base+1
                for r in conversations.conversations(activity="missed",limit=1000))
        with patch.object(frappe,"publish_realtime"):
            assert reviews.acknowledge(name)["reviewed"]
            assert reviews.acknowledge(name)["reviewed"]
        assert frappe.db.count(reviews.DOCTYPE,{"call":name})==1
        assert count()==base
        assert frappe.db.get_value("OneChat Contact",row.contact,"unread_count")==unread
        print("missed_review_unread_union_and_idempotence",True)
        for user in frappe.get_all("OneChat User",filters={"enabled":1},pluck="user",limit_page_length=20):
            if user=="Administrator" or not can_use_app(user) or not visible(doc,user):
                continue
            frappe.set_user(user)
            assert reviews.is_unreviewed(doc,user)
            assert any(r["name"]==name and r["unreviewed"] for r in inbox_activity.timeline(row.contact)["rows"])
            print("independent_agent_review_state",True)
            break
        else:
            print("independent_agent_review_state","no other eligible agent")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert not frappe.db.exists("OneChat Voice Call",name)
    assert not frappe.db.exists(reviews.DOCTYPE,{"call":name})
    print("synthetic_rows_rolled_back",True)
