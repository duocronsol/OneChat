"""Private customer choice correlation for ambiguous WhatsApp messages.

Only the authenticated provider adapter may call consume, after resolving
the exact customer/account. Never interpret arbitrary text as a token.
Tokens are opaque, short lived, one use, and stored only as digests.
"""
import hashlib
import re
import secrets
import frappe
from frappe.utils import now_datetime,add_to_date,get_datetime
from onechat.inbox import issue_store as store

DOCTYPE="OneChat Issue Choice"
TOKEN=re.compile(r"oci_[0-9a-f]{48}\Z")
MAX_CHOICES=9

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def pending(message):
    return frappe.db.get_value(store.MESSAGE,message,["name","whatsapp_contact","whatsapp_account","type",
        "issue_route_state","issue_conversation","is_reply"],as_dict=True,for_update=True)

def offer(contact,account,message):
    store.lock_contact(contact,account)
    row=pending(message)
    if not row or row.type!="Incoming" or row.issue_route_state!="Review" or row.issue_conversation or row.is_reply or (row.whatsapp_contact,row.whatsapp_account)!=(contact,account):store.deny()
    # Serialize replacement with consumption under the same contact lock.
    frappe.db.sql("update `tabOneChat Issue Choice` set state='Cancelled' where pending_message=%s and state='Pending'",(message,))
    rows=frappe.get_all(store.ISSUE,filters={"contact":contact,"whatsapp_account":account,"issue_access_state":"Verified","status":["in",["Open","Pending"]]},
        fields=["name","subject"],order_by="opened_at desc,name desc",limit_page_length=MAX_CHOICES+1)
    # Do not truncate existing choices silently; pagination is a later UI
    # adapter requirement. Leave the original message pending for triage.
    if len(rows)>MAX_CHOICES:return {"state":"too_many","choices":[]}
    batch=secrets.token_hex(24);expires=add_to_date(now_datetime(),minutes=15)
    choices=[]
    for target in [*rows,None]:
        token="oci_"+secrets.token_hex(24)
        frappe.get_doc(dict(doctype=DOCTYPE,record_key=digest(token),batch_key=batch,contact=contact,account=account,
            pending_message=message,target_issue=target.name if target else None,action="Continue" if target else "New",
            state="Pending",expires_at=expires)).insert(ignore_permissions=True)
        # WhatsApp list row title max 24 characters; stable suffix distinguishes similar subjects.
        title=((target.subject or "Conversation")[:15]+" · "+target.name[-5:])[:24] if target else "Start new conversation"
        choices.append({"id":token,"title":title,"description":(target.subject or "")[:72] if target else "Create a separate issue"})
    return {"state":"ready","choices":choices}

def consume(contact,account,token):
    if not isinstance(token,str) or not TOKEN.fullmatch(token):store.deny()
    store.lock_contact(contact,account)
    key=digest(token)
    row=frappe.db.get_value(DOCTYPE,key,["name","batch_key","contact","account","pending_message","target_issue","action","expires_at","state"],as_dict=True,for_update=True)
    if not row or row.state!="Pending" or (row.contact,row.account)!=(contact,account) or get_datetime(row.expires_at)<=now_datetime():store.deny()
    msg=pending(row.pending_message)
    if not msg or msg.type!="Incoming" or msg.issue_conversation or msg.issue_route_state!="Review" or (msg.whatsapp_contact,msg.whatsapp_account)!=(contact,account):store.deny()
    if row.action=="Continue" and row.target_issue:
        result=store.route_message(msg.name,explicit=row.target_issue)
    elif row.action=="New" and not row.target_issue:
        result=store.route_message(msg.name,new=True)
    else:store.deny()
    if result["action"] not in ("create","route"):store.deny()
    frappe.db.sql("update `tabOneChat Issue Choice` set state='Cancelled' where batch_key=%s and state='Pending'",(row.batch_key,))
    frappe.db.set_value(DOCTYPE,key,"state","Consumed",update_modified=False)
    return result
