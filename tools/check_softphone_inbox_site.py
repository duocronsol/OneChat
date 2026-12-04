"""Actual site permission and filtering check; no provider calls or sends."""
import secrets
from unittest.mock import patch
import frappe
from onechat.calling import extensions,phonebook
from onechat.collaboration import api, threads as t

def run():
    users=[r["user"] for r in extensions.directory()["rows"] if t.registered(r["user"])]
    a,b,c=users[:3]
    before={dt:frappe.db.count(dt) for dt in (*t.TABLES,"OneChat Contact","OneChat Message","OneChat Voice Call")}
    def nonce():return secrets.token_hex(16)
    try:
        with patch.object(frappe,"publish_realtime"):
            frappe.set_user(a)
            contacts=phonebook.external()
            assert len(contacts["rows"])<=40
            assert all(not r["calling_ready"] for r in contacts["rows"])
            # Actual query and no fake agents/contacts in result.
            assert not phonebook.external(search="__no-match-"+nonce())["rows"]
            base=api.inbox_counts()
            group=api.create_group([b],"UX integration "+nonce(),"Group",nonce())["name"]
            assert api.inbox_counts()["open"]==base["open"]+1
            sent=api.send_message(group,"Synthetic latest preview",nonce(),mentions=[b])
            assert any(r["name"]==group and r["preview"]=="Synthetic latest preview" for r in api.list_threads(query="UX integration",activity_filter="chats")["rows"])
            assert not any(r["name"]==group for r in api.list_threads(query="UX integration",activity_filter="calls")["rows"])
            frappe.set_user(b)
            assert any(r["name"]==group for r in api.list_threads(query="UX integration",view="mentions")["rows"])
            assert api.inbox_counts()["mentions"]>=1
            api.mark_read(group,sent["activity_seq"])
            assert not any(r["name"]==group for r in api.list_threads(query="UX integration",view="unread")["rows"])
            frappe.set_user(c)
            assert not any(r["name"]==group for r in api.list_threads(query="UX integration")["rows"])
            print("phonebook_read_only_and_typed_inbox_counts_activity_membership",True)
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in before.items())
    print("synthetic_rows_rolled_back_external_counts_unchanged",True)

if __name__=="__main__":
    import sys
    frappe.init(site=sys.argv[1],sites_path=sys.argv[2])
    frappe.connect()
    frappe.set_user("Administrator")
    try:run()
    finally:frappe.destroy()
