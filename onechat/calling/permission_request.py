"""Native Meta free-form call permission requests via the message ledger.

Never send automatically. Requires explicit confirmation, current contact
access, account pilot opt-in, open service window and live Meta permission
eligibility. A site/account/number Redis claim prevents duplicate sends by
different agents or retries after uncertain provider outcomes.
"""
import hashlib
import frappe
from frappe import _

DEFAULT_BODY="May we call you on WhatsApp to help with your request?"
TYPE="call_permission_request"
COOLDOWN=86400

def payload(body):
    if not isinstance(body,str) or not 0<len(body.strip())<=1024 or len(body)>1024 or "\x00" in body:
        raise ValueError("Invalid call permission request text.")
    return {"type":TYPE,"action":{"name":TYPE},"body":{"text":body.strip()}}

def deny():
    frappe.throw(_("Call permission request is unavailable."),frappe.PermissionError)

def scope(contact_name,*,issue=None):
    from onechat.calling import outbound_attempts as outbound,outbound_preflight as preflight
    from onechat.inbox import contact_accounts
    from onechat.workspace import numbers
    from onechat.workspace.session import require_app_user,require
    require_app_user()
    if not isinstance(contact_name,str) or not 0<len(contact_name)<=140:deny()
    account_name=frappe.db.get_value("OneChat Contact",contact_name,"whatsapp_account")
    if not outbound.enabled(account_name) or account_name in numbers.hidden():deny()
    account,number=preflight.issue_scope(issue,contact_name) if issue else preflight.scope(account_name,contact_name)
    if account.name!=account_name:deny()
    require("OneChat Message","create")
    # Unlike the legacy reply-window helper, missing window evidence is
    # not treated as an open service window.
    window=next((r for r in contact_accounts.rows_of(contact_name) if r.account==account_name),None)
    if not window or not contact_accounts.window_open(window):deny()
    if frappe.db.get_value("OneChat Contact",contact_name,"opted_out"):deny()
    return account,number

def key(account,number):
    return "onechat:call-permission-send:"+hashlib.sha256((str(account.phone_id)+"\n"+number).encode()).hexdigest()

def request_available(contact_name,*,issue=None):
    try:
        account,number=scope(contact_name,issue=issue)
        cache=frappe.cache()
        return not cache.exists(key(account,number))
    except Exception:return False

def validate_message(doc):
    # Only the dedicated endpoint can construct this message. Revalidate
    # destination and current permissions at the normal message hook.
    if not doc.flags.onechat_permission_request or doc.type!="Outgoing":deny()
    issue=doc.get("issue_conversation")
    if issue:
        if (not doc.flags.onechat_issue_writer or doc.reference_doctype!="OneChat Conversation"
                or doc.reference_name!=issue or doc.issue_route_state!="Linked"):deny()
        contact=doc.whatsapp_contact
    else:
        if doc.reference_doctype!="OneChat Contact":deny()
        contact=doc.reference_name
    if frappe.flags.onechat_permission_request_scope!=(frappe.session.user,doc.reference_name,doc.whatsapp_account,doc.to):deny()
    account,number=scope(contact,issue=issue)
    if doc.whatsapp_account!=account.name or doc.to!=number or doc.content_type!="interactive":deny()
    return payload(doc.message)

@frappe.whitelist(methods=["POST"])
def send(contact_name,body,confirm,issue=None):
    from onechat.calling import outbound_preflight as preflight
    if confirm!="SEND":deny()
    body=payload(body)["body"]["text"]
    account,number=scope(contact_name,issue=issue)
    # Fresh provider authority; a permission panel's stale response is
    # never sufficient. No request if calling is already permitted.
    permission=preflight.check(account.name,contact_name,issue=issue)
    if permission.get("can_request") is not True or permission.get("can_call") is True:deny()
    # Recheck the exact destination after the provider read.
    current,current_number=scope(contact_name,issue=issue)
    if current.name!=account.name or str(current.phone_id)!=str(account.phone_id) or current_number!=number:deny()
    cache=frappe.cache()
    if not cache.set(cache.make_key(key(current,number)),"1",ex=COOLDOWN,nx=True):
        return {"status":"cooldown"}
    # Retain the cooldown even on an uncertain send. Do not replay a POST.
    doc=frappe.get_doc({"doctype":"OneChat Message","type":"Outgoing","message_type":"Manual",
        "source":"Agent","content_type":"interactive","whatsapp_account":current.name,"to":number,
        "reference_doctype":"OneChat Contact","reference_name":contact_name,
        "message":body,"buttons":frappe.as_json({"type":TYPE})})
    if issue:
        from onechat.inbox import issue_store as store
        store.lock_contact(contact_name,current.name)
        current,current_number=scope(contact_name,issue=issue)
        doc.update({"whatsapp_contact":contact_name,"reference_doctype":store.ISSUE,"reference_name":issue,
            "issue_conversation":issue,"issue_route_state":"Linked"})
        doc.flags.onechat_issue_writer=True
    doc.flags.onechat_permission_request=True
    previous=frappe.flags.onechat_permission_request_scope
    frappe.flags.onechat_permission_request_scope=(frappe.session.user,issue or contact_name,current.name,number)
    try:
        doc.insert(ignore_permissions=bool(issue))
        if not doc.message_id or doc.status!="Success":return {"status":"unknown"}
    except Exception:
        # Roll back partial message insertion but never remove the claim.
        frappe.db.rollback()
        return {"status":"unknown"}
    finally:frappe.flags.onechat_permission_request_scope=previous
    if issue:
        from onechat.automation import engine
        from onechat.inbox import issue_store as store
        engine.stop_for_issue_agent(issue)
        frappe.db.set_value(store.ISSUE,issue,{"issue_last_message_at":doc.creation,
            "agent_replies":int(frappe.db.get_value(store.ISSUE,issue,"agent_replies") or 0)+1},update_modified=False)
    return {"status":"sent","reference":doc.name}

def is_reply(message):
    return isinstance(message,dict) and isinstance(message.get("interactive"),dict) and message["interactive"].get("type")=="call_permission_reply"

def reply_summary(message):
    """Advisory permission update only; never an authorization decision."""
    if not is_reply(message):return None
    reply=message["interactive"].get("call_permission_reply")
    if not isinstance(reply,dict):return None
    response,source=reply.get("response"),reply.get("response_source")
    if response not in ("accept","reject") or source not in ("user_action","automatic"):return None
    if response=="reject":return "rejected"
    permanent=reply.get("is_permanent")
    if type(permanent) is not bool:return None
    if permanent:return "permanent"
    expiry=reply.get("expiration_timestamp")
    if not isinstance(expiry,str) or not expiry.isdecimal() or len(expiry)>16:return None
    return "temporary"

def consume_reply(message,phone_id,waba_id,raw,header):
    """Consume only exact signed account/control messages; no automation or
    ordinary message insertion, and no cached grant to place a call."""
    from onechat.calling.meta import verify_account_signature
    from onechat.calling.ledger import exact_contact
    from onechat.calling.signaling import checked_id,SignalError
    from onechat.calling.direct_agent import registered
    from onechat.inbox import visibility
    from onechat.workspace.session import can_read
    from onechat.calling.outbound_contract import destination
    if not reply_summary(message) or not phone_id or not waba_id:return
    try:
        number=destination(message.get("from"))
        mid=checked_id(message.get("id"))
        scoped=message.get("from_user_id")
        if isinstance(scoped,str) and scoped.isdecimal() and scoped!=number:return
    except SignalError:return
    rows=frappe.get_all("OneChat Account",filters={"phone_id":str(phone_id),"business_id":str(waba_id),
        "channel":"WhatsApp","status":"Active"},pluck="name",limit_page_length=2)
    if len(rows)!=1:return
    account=frappe.get_doc("OneChat Account",rows[0])
    if not verify_account_signature(account.get_password("app_secret",raise_exception=False),raw,header):return
    cache=frappe.cache()
    dedupe="onechat:call-permission-reply:"+hashlib.sha256((account.name+"\n"+mid).encode()).hexdigest()
    if not cache.set(cache.make_key(dedupe),"1",ex=86400,nx=True):return
    # Mobile endpoint evidence is owner-only and independent of CRM identity.
    try:
        from onechat.calling.mobile_readiness import invalidate_reply
        invalidate_reply(account,number)
    except Exception:pass
    contact=exact_contact(account.name,number)
    if not contact:return
    for user in set(visibility.app_users()):
        try:
            if registered(user,account.name) and visibility.can_see(contact,user) and can_read("OneChat Contact",contact,user):
                frappe.publish_realtime("onechat_call_permission_changed",{},user=user,after_commit=True)
        except Exception:continue
