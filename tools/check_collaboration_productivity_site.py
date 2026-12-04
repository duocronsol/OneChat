"""Rollback-only site verification. No delivery or real calls."""
import secrets
from unittest.mock import patch
import frappe
from onechat.collaboration import api, threads as t, productivity as p
from onechat.calling import extensions

def nonce():return secrets.token_hex(16)
def denied(fn):
    try:fn()
    except frappe.PermissionError:return
    raise AssertionError("Permission check failed")

def execute():
    assert frappe.session.user=="Administrator"
    count={dt:frappe.db.count(dt) for dt in (*t.TABLES,p.REACTION,"OneChat Message","OneChat Voice Call","OneChat Conversation")}
    users=[r["user"] for r in extensions.directory()["rows"] if t.registered(r["user"])]
    A,B,C=users[:3]
    try:
        with patch.object(frappe,"publish_realtime"):
            frappe.set_user(A)
            group=api.create_group([B],"Synthetic productivity group "+nonce()[:8],"Group",nonce())["name"]
            first=api.send_message(group,"Private prior message",nonce())
            api.add_member(group,C)
            sent=api.send_message(group,"Reply and mention",nonce(),reply_to=first["name"],mentions=[B,C])
            assert api.timeline(group)["rows"][-1]["reply"]["body"]=="Private prior message"
            api.set_reaction(group,sent["name"],"like",1)
            api.set_reaction(group,sent["name"],"like",1)
            api.set_preference(group,"pinned",1)
            api.set_preference(group,"muted",1)
            assert api.timeline(group)["pinned"] and api.timeline(group)["muted"]
            assert next(r for r in api.list_threads(query="Synthetic productivity group")["rows"] if r["name"]==group)["pinned"]
            assert not any(r["name"]==group for r in api.list_threads(query="no-match-"+nonce())["rows"])
            frappe.set_user(B)
            assert not api.timeline(group)["pinned"] and not api.timeline(group)["muted"]
            assert any(r["name"]==group for r in api.list_threads(view="mentions")["rows"])
            row=api.timeline(group)["rows"][-1]
            assert row["mentioned"] and row["reply"]["body"]=="Private prior message"
            assert row["reactions"]==[{"reaction":"like","count":1,"mine":False}]
            api.set_reaction(group,sent["name"],"like",1)
            assert api.timeline(group)["rows"][-1]["reactions"]==[{"reaction":"like","count":2,"mine":True}]
            api.mark_read(group,sent["activity_seq"])
            assert not any(r["name"]==group for r in api.list_threads(view="mentions")["rows"])
            frappe.set_user(C)
            row=api.timeline(group)["rows"][-1]
            assert row["reply"] is None and row["mentioned"]
            denied(lambda:api.send_message(group,"not visible",nonce(),reply_to=first["name"]))
            denied(lambda:api.set_reaction(group,first["name"],"like",1))
            frappe.set_user(A)
            api.remove_member(group,C)
            denied(lambda:api.send_message(group,"removed",nonce(),mentions=[C]))
            frappe.set_user(C)
            denied(lambda:api.set_preference(group,"pinned",1))
            denied(lambda:api.set_reaction(group,sent["name"],"like",1))
            frappe.set_user(A)
            api.set_reaction(group,sent["name"],"like",0)
            assert next(r for r in api.timeline(group)["rows"] if r["name"]==sent["name"])["reactions"]==[{"reaction":"like","count":1,"mine":False}]
            print("reply_cutoff_mentions_read_state_reactions_preferences_search",True)
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in count.items())
    print("synthetic_productivity_rows_rolled_back_external_counts_unchanged",True)

if __name__=="__main__":
    import sys
    frappe.init(site=sys.argv[1],sites_path=sys.argv[2])
    frappe.connect()
    frappe.set_user("Administrator")
    try:execute()
    finally:frappe.destroy()
