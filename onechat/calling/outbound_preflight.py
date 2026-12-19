"""Read-only per-contact Meta permission preflight; never places a call."""
import time
import frappe
from onechat.calling import outbound_contract as contract
from onechat.calling.ledger import account_enabled,exact_contact
from onechat.calling.direct_agent import registered
from onechat.inbox import visibility
from onechat.workspace.session import can_read
from onechat.calling.signaling import SignalError

def scope(account_name,contact_name,*,user=None):
    user=user or frappe.session.user
    if not (account_enabled(account_name) and registered(user,account_name)
        and visibility.can_see(contact_name,user) and can_read("OneChat Contact",contact_name,user)):
        frappe.throw("Call permission is unavailable.",frappe.PermissionError)
    return destination_scope(account_name,contact_name)

def destination_scope(account_name,contact_name):
    """Private immutable provider destination check, not a user grant."""
    contact=frappe.get_doc("OneChat Contact",contact_name)
    if contact.channel!="WhatsApp" or contact.disable or contact.whatsapp_account!=account_name:
        frappe.throw("Call permission is unavailable.",frappe.PermissionError)
    number=contract.destination(contact.wa_number)
    if exact_contact(account_name,number)!=contact_name:
        frappe.throw("Call permission is unavailable.",frappe.PermissionError)
    account=frappe.get_doc("OneChat Account",account_name)
    phone=str(account.phone_id)
    if account.channel!="WhatsApp" or account.status!="Active" or not phone.isdecimal() or str(account.url).rstrip("/")!="https://graph.facebook.com":
        raise SignalError("Calling account is unavailable.")
    return account,number

def issue_scope(issue, contact_name=None, *, user=None):
    """A verified open issue's owner is authorized for its exact workline only."""
    from onechat.inbox import issue_store as store, issue_security as security
    from onechat.workspace.session import can_read
    user=user or frappe.session.user
    if not security.ready() or not can_read(store.ISSUE,user=user):
        store.deny()
    row=store.read(issue,user)
    if (row.issue_access_state!="Verified" or row.status=="Resolved" or row.assigned_to!=user
            or row.channel!="WhatsApp" or (contact_name and row.contact!=contact_name)
            or not account_enabled(row.whatsapp_account) or not registered(user,row.whatsapp_account)):
        store.deny()
    return destination_scope(row.whatsapp_account,row.contact)

def check(account_name,contact_name,*,issue=None):
    account,number=issue_scope(issue,contact_name) if issue else scope(account_name,contact_name)
    if account.name!=account_name:
        frappe.throw("Call permission is unavailable.",frappe.PermissionError)
    phone=str(account.phone_id)
    from onechat.whatsapp.accounts import graph
    try:
        response=graph(account,phone+"/call_permissions",params={"user_wa_id":number},method="GET")
    except Exception as exc:
        reason = {138013:"provider_restricted",138000:"calling_disabled",138014:"quality_restricted",138015:"account_ineligible",613:"provider_throttled"}.get(getattr(exc,"code",None),"provider_error")
        return {"status":"unavailable","can_call":False,"can_request":False,"reason":reason}
    return contract.permission(response,int(time.time()))

@frappe.whitelist(methods=["POST"])
def contact_permission(contact_name=None, issue=None):
    """Explicit, permission-scoped read from Meta. No automatic polling/sends."""
    from onechat.workspace.session import require_app_user
    require_app_user()
    user=frappe.session.user
    if issue:
        from onechat.inbox import issue_store as store
        exact,_=issue_scope(issue,contact_name)
        contact_name=store.read(issue,user).contact
        account=exact.name
    else:
        account=None
    if not issue and not (isinstance(contact_name,str) and 0<len(contact_name)<=140
        and visibility.can_see(contact_name,user) and can_read("OneChat Contact",contact_name,user)):
        frappe.throw("Call permission is unavailable.",frappe.PermissionError)
    account=account or frappe.db.get_value("OneChat Contact",contact_name,"whatsapp_account")
    # Shared Redis throttle per agent/contact; never use a caller-supplied account.
    if not account or not account_enabled(account) or not registered(user,account):
        return {"status":"unavailable","can_call":False,"can_request":False,"reason":"agent_or_account_unavailable"}
    from hashlib import sha256
    key="onechat:outbound-check:"+sha256((user+"\n"+contact_name).encode()).hexdigest()
    if not frappe.cache().set(frappe.cache().make_key(key),"1",ex=5,nx=True):
        return {"status":"throttled","can_call":False,"can_request":False}
    result=check(account,contact_name,issue=issue)
    from onechat.calling.outbound_attempts import enabled,capabilities
    if result.get("can_call") and enabled(account):
        result["outbound_ready"]=bool((not issue or frappe.db.has_column("OneChat Outbound Attempt","issue_conversation")) and capabilities())
        from onechat.calling.mixed_switch import enabled as mixed_enabled,reverse_ready
        result["mixed_ready"]=bool(result["outbound_ready"] and reverse_ready() and mixed_enabled(account))
        result["account"]=account
        from onechat.calling.internal_pair import advisory
        result["internal_pair_ready"]=bool(result["outbound_ready"] and frappe.db.has_column("OneChat Outbound Attempt","held_internal") and advisory(user,account))
    if result.get("can_request") and not result.get("can_call"):
        from onechat.calling.permission_request import request_available
        result["request_ready"]=request_available(contact_name,issue=issue)
    return result
