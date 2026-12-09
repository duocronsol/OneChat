"""Private signed callback adapter. Not installed in the live webhook route.

The raw signed envelope is the sole source of account and event data. This
adapter is bounded, does not create contacts, and consumes only recognized
private candidate/provider identities through mobile_provider.route.
"""
import json
import frappe
from onechat.calling.signaling import MAX_BODY
from onechat.calling.outbound_events import parse
from onechat.calling.meta import verify_account_signature
from onechat.calling import mobile_provider as provider

MAX_ENTRIES=16
MAX_CHANGES=16
MAX_EVENTS=100

def accept_signed(raw,header):
    if not provider.ready() or not isinstance(raw,bytes) or len(raw)>MAX_BODY or not isinstance(header,str):return 0
    try:envelope=json.loads(raw)
    except (ValueError,UnicodeError,RecursionError):return 0
    if not isinstance(envelope,dict) or envelope.get("object")!="whatsapp_business_account":return 0
    entries=envelope.get("entry")
    if not isinstance(entries,list) or len(entries)>MAX_ENTRIES:return 0
    count=0
    budget=MAX_EVENTS
    for entry in entries:
        if not isinstance(entry,dict):continue
        waba=entry.get("id")
        changes=entry.get("changes")
        if not isinstance(waba,str) or not waba.isdecimal() or not 1<=len(waba)<=64 or not isinstance(changes,list) or len(changes)>MAX_CHANGES:continue
        for change in changes:
            if not isinstance(change,dict) or change.get("field")!="calls":continue
            value=change.get("value")
            if not isinstance(value,dict):continue
            metadata=value.get("metadata")
            if not isinstance(metadata,dict):continue
            phone=metadata.get("phone_number_id")
            if not isinstance(phone,str) or not phone.isdecimal() or not 1<=len(phone)<=64:continue
            rows=frappe.get_all("OneChat Account",filters={"phone_id":phone,"business_id":waba,"channel":"WhatsApp","status":"Active"},pluck="name",limit_page_length=2)
            if len(rows)!=1:continue
            account=frappe.get_doc("OneChat Account",rows[0])
            if not verify_account_signature(account.get_password("app_secret",raise_exception=False),raw,header):continue
            for event in parse(value):
                if not budget:return count
                budget-=1
                if provider.route(account.name,phone,event,business_id=waba):count+=1
    return count
