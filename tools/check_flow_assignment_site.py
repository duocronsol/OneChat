"""Rollback-only site test: synthetic call, mocked media, no outbound events."""
import hashlib
import secrets
from unittest.mock import patch
import frappe
from frappe.utils import now_datetime
from onechat.calling import flow_assignment as a, ledger
from onechat.calling.direct_agent import registered
from onechat.calling.agent import visible, account_enabled
from onechat.workspace.session import can
from onechat.inbox import conversations

def execute():
    assert frappe.session.user=="Administrator"
    candidates=frappe.get_all("OneChat Contact",filters={"disable":0,"channel":"WhatsApp",
        "whatsapp_account":["is","set"]},fields=["name","whatsapp_account","assigned_to",
        "team","conversation_status","unread_count"],limit_page_length=100)
    users=frappe.get_all("OneChat User",filters={"enabled":1},pluck="user",limit_page_length=100)
    selected=None
    for c in candidates:
        if not account_enabled(c.whatsapp_account):continue
        for user in users:
            if registered(user,c.whatsapp_account) and can("OneChat Contact","write",c.name,user):
                selected=(c,user);break
        if selected:break
    assert selected,"No eligible write-capable agent/contact pair"
    contact,user=selected
    name=hashlib.sha256(secrets.token_bytes(32)).hexdigest()
    now=now_datetime()
    account=contact.whatsapp_account
    phone=frappe.db.get_value("OneChat Account",account,"phone_id")
    try:
        frappe.db.set_value("OneChat Contact",contact.name,{"assigned_to":None,"team":None,
            "conversation_status":"Open"},update_modified=False)
        doc=frappe.get_doc({"doctype":ledger.CALL,"name":name,"call_key":name,
            "call_id":"synthetic-"+name,"phone_id":phone,"peer":"synthetic","account":account,
            "contact":contact.name,"status":"Connected","agent":user,"started_at":now,
            "last_handoff_at":now,"assign_on_connect":1})
        doc.db_insert()
        assert visible(doc,user)
        with patch.object(frappe.db,"rollback"),patch.object(ledger,"control",return_value={"agent":"connecting","agent_ice":"checking"}),patch.object(conversations,"publish") as publish:
            assert a.apply(name) is None
            assert not frappe.db.get_value("OneChat Contact",contact.name,"assigned_to")
            publish.assert_not_called()
        with patch.object(frappe.db,"rollback"),patch.object(ledger,"control",return_value={"agent":"connected","agent_ice":"completed"}),patch.object(conversations,"publish") as publish:
            assert a.apply(name)=="Assigned"
            assert frappe.db.get_value("OneChat Contact",contact.name,"assigned_to")==user
            assert frappe.db.get_value(ledger.CALL,name,"assignment_outcome")=="Assigned"
            assert a.apply(name) is None
            publish.assert_called_once_with(contact.name)
            frappe.db.set_value(ledger.CALL,name,{"assign_on_connect":1,"assignment_outcome":None})
            assert a.apply(name)=="Already assigned"
            publish.assert_called_once()
        assert frappe.db.get_value("OneChat Contact",contact.name,"unread_count")==contact.unread_count
        print("media_gate_assignment_idempotence_no_message_counter_change",True)
    finally:
        frappe.db.rollback()
    assert not frappe.db.exists(ledger.CALL,name)
    restored=frappe.db.get_value("OneChat Contact",contact.name,["assigned_to","team","conversation_status"],as_dict=True)
    assert all(restored[k]==contact[k] for k in restored)
    print("synthetic_call_and_temporary_contact_changes_rolled_back",True)
