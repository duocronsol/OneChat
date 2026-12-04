"""Rollback-only integration test. Never starts media or publishes notifications."""
import secrets
import frappe
from frappe.utils import now_datetime, add_to_date
from onechat.calling import internal_sessions as s, extensions
from onechat.calling.direct_agent import registered

def execute():
    assert frappe.session.user == "Administrator"
    users = [r for r in extensions.directory()["rows"] if r["extension"] and registered(r["user"])]
    assert len(users) >= 3, "Need three registered agents"
    a,b,c = users[:3]
    ids=[]
    before=frappe.db.count(s.DOCTYPE)
    try:
        # Only transaction-local availability changes, no hooks/notifications.
        for r in (a,b,c):
            frappe.db.set_value("OneChat User",{"user":r["user"]},"availability","Available",update_modified=False)
        nonce=secrets.token_hex(16)
        row=s.create(a["user"],b["extension"],nonce)
        key=row["name"];ids.append(key)
        assert row["status"]=="Ringing" and row["transport"]=="Internal"
        assert s.create(a["user"],b["extension"],nonce)["name"]==key
        assert s.get(key,b["user"])["caller_extension"]==a["extension"]
        for operation in (lambda:s.get(key,c["user"]),lambda:s.participant_action(key,c["user"],"accept"),
                          lambda:s.create(a["user"],c["extension"],nonce),
                          lambda:s.create(a["user"],a["extension"],secrets.token_hex(16))):
            try: operation()
            except frappe.PermissionError: pass
            else: raise AssertionError("Unauthorized operation accepted")
        for operation in (lambda:s.create(c["user"],b["extension"],secrets.token_hex(16)),
                          lambda:s.participant_action(key,a["user"],"accept")):
            try: operation()
            except frappe.ValidationError: pass
            else: raise AssertionError("Busy or wrong-role action accepted")
        assert s.participant_action(key,b["user"],"accept")["status"]=="Connecting"
        assert not s.get(key,a["user"])["connected_at"]
        assert s.service_action(key,"media_connected")["status"]=="Connected"
        assert s.participant_action(key,a["user"],"hangup")["status"]=="Completed"
        assert s.service_action(key,"media_connected")["status"]=="Completed"
        expired=s.create(a["user"],b["extension"],secrets.token_hex(16))
        ids.append(expired["name"])
        frappe.db.set_value(s.DOCTYPE,expired["name"],"deadline",add_to_date(now_datetime(),seconds=-1))
        assert s.participant_action(expired["name"],b["user"],"accept")["status"]=="Missed"
        print("participant_scope_idempotency_busy_roles_media_gate_expiry",True)
    finally:
        frappe.db.rollback()
    assert frappe.db.count(s.DOCTYPE)==before and all(not frappe.db.exists(s.DOCTYPE,k) for k in ids)
    print("synthetic_sessions_rolled_back",True)

if __name__ == "__main__":
    import sys
    frappe.init(site=sys.argv[1],sites_path=sys.argv[2])
    frappe.connect()
    frappe.set_user("Administrator")
    try: execute()
    finally: frappe.destroy()
