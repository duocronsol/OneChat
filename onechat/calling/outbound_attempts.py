"""Native business-initiated calling: private device-bound, durable attempts.

All provider writes are gated by an explicit account feature, fresh Meta
permission and a one-shot committed dispatch claim. No retry of an uncertain
connect request. Existing inbound calls use their own call IDs and media.
"""
import hashlib
import re
import frappe
from frappe import _
from frappe.utils import now_datetime,add_to_date,get_datetime
from onechat.calling import reservations, outbound_contract as contract, outbound_preflight as preflight
from onechat.calling import internal_signal_policy as device
from onechat.calling.signaling import SignalError
from onechat.calling.client import request_voice
from onechat.calling.ledger import account_enabled
from onechat.calling.outbound_events import KEY,parse

DOCTYPE="OneChat Outbound Attempt"
LIVE=("Reserved","Prepared","Queued","Dispatching","Dialing","Ringing","Connecting","Connected","Held","Closing","Unknown")
TERMINAL=("Completed","Rejected","Failed","Expired")
WAITING=("Dispatching","Dialing","Ringing","Connecting")
HEARTBEAT=45
def ready():return frappe.db.table_exists(DOCTYPE)
def enabled(account):
    from onechat.calling.settings import feature
    return bool(ready() and account_enabled(account) and feature(account,"voice_outbound"))
def deny():frappe.throw(_("Outbound call is unavailable."),frappe.PermissionError)
def media(doc,op,sdp=None):
    return request_voice(frappe.local.site,doc.phone_id,"out-"+doc.name,op,sdp)
def capabilities():
    try:
        result=request_voice(frappe.local.site,"configuration-test","outbound-capabilities","capabilities")
        return result.get("outbound") is True
    except Exception:return False
def key_for(account,call_id):
    return hashlib.sha256((account+"\n"+call_id).encode()).hexdigest()
def lock(name):
    if not isinstance(name,str) or not KEY.fullmatch(name):return None
    if not frappe.db.sql("select name from `tabOneChat Outbound Attempt` where name=%s for update",(name,)):return None
    return frappe.get_doc(DOCTYPE,name,for_update=True)
def owned(name,token):
    from onechat.workspace.session import require_app_user
    require_app_user()
    if not ready():deny()
    doc=lock(name)
    if not doc or doc.agent!=frappe.session.user or not device.matches(doc.device_digest,token):deny()
    return doc
def public(doc,media_ready=False):
    result={"name":doc.name,"contact":doc.contact,"account":doc.account,"status":doc.status,"deadline":doc.deadline,
        "connected_at":doc.connected_at,"failure_stage":doc.failure_stage,"media_ready":bool(media_ready)}
    from onechat.calling.route_access import chat_access
    result["conversation_access"]=chat_access(doc,frappe.session.user)
    if getattr(doc,"issue_conversation",None):
        from onechat.inbox import issue_store as store
        row=frappe.db.get_value(store.ISSUE,doc.issue_conversation,store.FIELDS,as_dict=True)
        if row and (row.contact,row.whatsapp_account)==(doc.contact,doc.account) and store.allowed(row,frappe.session.user):
            result["issue"]=row.name
        # Existing global call controls must not link to a legacy contact thread.
        result["conversation_access"]=False
    if not result["conversation_access"] and not result.get("issue"):result["contact"]=None
    if doc.status in ("Connected","Held"):
        from onechat.calling import outbound_attended as transfer
        result["attended_phase"]=getattr(doc,"attended_phase",None)
        result["attended_enabled"]=doc.status=="Held" and transfer.enabled() and transfer.available()
    return result
def save(doc):
    doc.save(ignore_permissions=True)
    from onechat.calling.outbound_history import invalidate
    invalidate(doc,doc.get_doc_before_save())
def deadline(doc,seconds):doc.deadline=add_to_date(now_datetime(),seconds=seconds)
def expired(doc):return not doc.deadline or get_datetime(doc.deadline)<=now_datetime()
def accepted_route(doc):
    """Only a previously committed, provider-bound handoff is a live grant.
    This is private ledger state, never supplied by an RPC caller.
    """
    return bool(doc.status in ("Connected","Held") and doc.provider_accepted
        and doc.answer_applied and doc.provider_id and not doc.media_closed
        and int(getattr(doc,"transfer_count",0) or 0)>0 and doc.agent and doc.device_digest)


def live_destination(doc,user):
    from onechat.calling.route_access import destination_allowed
    if not enabled(doc.account) or not destination_allowed(doc,user):deny()
    account,number=preflight.destination_scope(doc.account,doc.contact)
    if account.name!=doc.account or str(account.phone_id)!=doc.phone_id or number!=doc.destination:deny()
    return account


def check_scope(doc):
    if not enabled(doc.account):deny()
    if accepted_route(doc) and doc.agent==frappe.session.user:
        return live_destination(doc,doc.agent)
    issue=getattr(doc,"issue_conversation",None)
    account,number=preflight.issue_scope(issue,doc.contact) if issue else preflight.scope(doc.account,doc.contact)
    if account.name!=doc.account or str(account.phone_id)!=doc.phone_id or number!=doc.destination:deny()
    return account

def close_local(doc):
    if doc.media_closed:return
    try:
        doc.media_closed=int(media(doc,"close").get("ok") is True)
    except Exception:pass
def enqueue_cleanup(doc):
    frappe.enqueue("onechat.calling.outbound_attempts.cleanup",name=doc.name,queue="short",timeout=60,enqueue_after_commit=True)
def finalize(doc,status,stage=None):
    if stage:doc.failure_stage=stage
    close_local(doc)
    if not doc.media_closed:
        doc.status="Closing";deadline(doc,120);save(doc);enqueue_cleanup(doc);return
    doc.status=status;doc.ended_at=now_datetime();save(doc)
def begin_close(doc,stage=None):
    if doc.status in TERMINAL:
        enqueue_cleanup(doc);return
    if doc.status!="Closing":
        doc.status="Closing";deadline(doc,120)
    if stage:doc.failure_stage=stage
    close_local(doc);save(doc)
    enqueue_cleanup(doc)

@frappe.whitelist(methods=["POST"])
def reserve(contact_name,attempt_key,token,held_inbound=None,held_internal=None,issue=None):
    from onechat.workspace.session import require_app_user
    require_app_user()
    if not ready() or not isinstance(attempt_key,str) or not KEY.fullmatch(attempt_key) or not isinstance(contact_name,str) or not 0<len(contact_name)<=140:deny()
    if held_internal is not None and (held_inbound or not frappe.db.has_column(DOCTYPE,"held_internal") or not isinstance(held_internal,str) or not re.fullmatch(r"[a-f0-9]{64}",held_internal)):deny()
    if held_inbound is not None and (not isinstance(held_inbound,str) or not 0<len(held_inbound)<=140):deny()
    try:digest=device.claim_digest(token)
    except ValueError:deny()
    user=frappe.session.user
    if issue and not frappe.db.has_column(DOCTYPE,"issue_conversation"):deny()
    account_name=frappe.db.get_value("OneChat Contact",contact_name,"whatsapp_account")
    if not enabled(account_name) or not capabilities():deny()
    account,number=preflight.issue_scope(issue,contact_name) if issue else preflight.scope(account_name,contact_name)
    if account.name!=account_name:deny()
    reservations.lock_user(user)
    old=lock(attempt_key)
    if old:
        if old.agent!=user or old.contact!=contact_name or (getattr(old,"issue_conversation",None) or None)!=(issue or None) or not device.matches(old.device_digest,token) or (getattr(old,"held_inbound",None) or None)!=held_inbound or (getattr(old,"held_internal",None) or None)!=held_internal:deny()
        return public(old)
    if not reservations.available_agent(user):deny()
    from onechat.calling import mixed_switch
    if held_inbound:
        mixed_switch.verify_reverse(user,held_inbound,account.name,str(account.phone_id),contact_name,digest)
    elif held_internal:
        from onechat.calling.internal_pair import outbound_admission
        outbound_admission(user,held_internal,account.name,digest)
    elif reservations.capacity_conflict(user,"",now_datetime(),locking=True):frappe.throw(_("Finish your current call first."))
    # One attempt to a contact at a time, even across agents. Serialize
    # duplicate destinations via contact row; different contacts remain parallel.
    frappe.db.sql("select name from `tabOneChat Contact` where name=%s for update",(contact_name,))
    account,number=preflight.issue_scope(issue,contact_name) if issue else preflight.scope(account_name,contact_name)
    if account.name!=account_name:deny()
    if held_inbound:
        mixed_switch.verify_reverse(user,held_inbound,account.name,str(account.phone_id),contact_name,digest)
    if held_internal:outbound_admission(user,held_internal,account.name,digest)
    if frappe.db.sql("select name from `tabOneChat Outbound Attempt` where contact=%s and account=%s and status in "+LIVE_SQL+" for update",(contact_name,account_name)):
        frappe.throw(_("This contact already has an outbound call in progress."))
    doc=frappe.get_doc({"doctype":DOCTYPE,"attempt_key":attempt_key,"agent":user,"account":account_name,
        "contact":contact_name,"phone_id":str(account.phone_id),"destination":number,"device_digest":digest,"status":"Reserved","deadline":add_to_date(now_datetime(),seconds=45)})
    if issue:doc.issue_conversation=issue
    if held_inbound:doc.held_inbound=held_inbound
    if held_internal:doc.held_internal=held_internal
    doc.insert(ignore_permissions=True)
    return public(doc)

LIVE_SQL="("+",".join("'"+s+"'" for s in LIVE)+")"

def owned_serialized(name,token):
    from onechat.workspace.session import require_app_user
    require_app_user()
    reservations.lock_user(frappe.session.user)
    return owned(name,token)

def reverse_valid(doc,*,admitting=True,allow_ended=False):
    from onechat.calling.mixed_switch import recheck_reverse
    try:
        recheck_reverse(doc,admitting=admitting,allow_ended=allow_ended)
        return True
    except Exception:return False

@frappe.whitelist(methods=["POST"])
def prepare(name,token,sdp):
    doc=owned_serialized(name,token)
    if doc.status not in ("Reserved","Prepared") or expired(doc):deny()
    check_scope(doc)
    device.validate_sdp(sdp)
    if not reverse_valid(doc):
        finalize(doc,"Failed","held_source_unavailable");return {"call":public(doc)}
    try:
        offer=media(doc,"outbound_offer").get("sdp")
        if not isinstance(offer,str) or not offer.startswith("v=0"):raise SignalError("Missing media offer.")
        answer=media(doc,"agent_offer",sdp).get("sdp")
        if not isinstance(answer,str) or not answer.startswith("v=0"):raise SignalError("Missing agent answer.")
    except Exception:
        finalize(doc,"Failed","media_prepare")
        return {"call":public(doc)}
    doc.status="Prepared";deadline(doc,45);save(doc)
    return {"call":public(doc),"sdp":answer}

@frappe.whitelist(methods=["POST"])
def dial(name,token):
    doc=owned_serialized(name,token)
    if doc.status!="Prepared":return public(doc)
    if expired(doc):finalize(doc,"Expired");return public(doc)
    check_scope(doc)
    if not reverse_valid(doc):
        finalize(doc,"Failed","held_source_unavailable");return public(doc)
    try:state=media(doc,"status")
    except Exception:return public(doc)
    if state.get("agent")!="connected" or state.get("held") is not True or state.get("outbound") is not True:return public(doc)
    doc.status="Queued";deadline(doc,45);save(doc)
    # Preserve inbound IVR preparation capacity. Outbound dispatch uses
    # normal short workers until dedicated outbound workers are provisioned.
    frappe.enqueue("onechat.calling.outbound_attempts.dispatch",name=name,queue="short",timeout=120,enqueue_after_commit=True)
    return public(doc)

def bind(doc,provider_id):
    if doc.provider_id and doc.provider_id!=provider_id:return False
    key=key_for(doc.account,provider_id)
    other=frappe.db.get_value(DOCTYPE,{"provider_key":key},"name")
    if other and other!=doc.name:return False
    doc.provider_id=provider_id;doc.provider_key=key
    return True

def dispatch(name):
    """Trusted worker; once Dispatching is durable, never repeat connect."""
    if not ready() or not isinstance(name,str) or not KEY.fullmatch(name):return
    user=frappe.db.get_value(DOCTYPE,name,"agent")
    if not user:return
    reservations.lock_user(user)
    doc=lock(name)
    if not doc or doc.agent!=user or doc.status!="Queued":return
    if expired(doc):finalize(doc,"Expired");return
    previous=frappe.session.user
    try:
        frappe.set_user(doc.agent)
        account=check_scope(doc)
        if not reverse_valid(doc):
            finalize(doc,"Failed","held_source_unavailable");return
        if not preflight.check(doc.account,doc.contact,issue=getattr(doc,"issue_conversation",None)).get("can_call"):
            finalize(doc,"Failed","permission");return
        status=media(doc,"status")
        if status.get("agent")!="connected" or status.get("held") is not True:raise SignalError("Agent media unavailable.")
        payload=contract.connect_payload(doc.destination,media(doc,"outbound_offer").get("sdp"),doc.name)
        if not reverse_valid(doc):
            finalize(doc,"Failed","held_source_unavailable");return
    except Exception:
        finalize(doc,"Failed","dispatch_preflight");return
    finally:frappe.set_user(previous)
    if expired(doc):finalize(doc,"Expired");return
    doc.status="Dispatching";deadline(doc,90);save(doc)
    # Must be committed before the irreversible provider side effect.
    frappe.db.commit()
    try:
        from onechat.whatsapp.accounts import graph
        provider_id=contract.response_id(graph(account,str(account.phone_id)+"/calls",method="POST",payload=payload))
    except Exception:
        doc=lock(name)
        if doc and doc.status=="Dispatching" and not doc.provider_id:
            doc.status="Unknown";doc.failure_stage="provider_unknown";deadline(doc,120);close_local(doc);save(doc)
        return
    doc=lock(name)
    if not doc:return
    if not bind(doc,provider_id):
        begin_close(doc,"provider_identity_conflict");return
    if doc.status=="Dispatching":
        doc.status="Dialing";deadline(doc,90)
    save(doc)
    if doc.status in ("Closing","Unknown",*TERMINAL):enqueue_cleanup(doc)

def pending_key(account,phone_id,provider_id,kind):
    return "onechat:outbound-status:"+hashlib.sha256((account+"\n"+phone_id+"\n"+provider_id+"\n"+kind).encode()).hexdigest()

def defer_status(account,phone_id,event):
    if event.destination and event.kind in ("ringing","accepted","rejected","ended","failed"):
        frappe.cache().set_value(pending_key(account,phone_id,event.call_id,event.kind),event.destination,expires_in_sec=180)

def reconcile_pending(doc):
    if not doc.provider_id:return
    from onechat.calling.outbound_events import Event
    for kind in ("failed","ended","rejected","accepted","ringing"):
        key=pending_key(doc.account,doc.phone_id,doc.provider_id,kind)
        number=frappe.cache().get_value(key)
        if number==doc.destination:
            frappe.cache().delete_value(key)
            record(doc.account,doc.phone_id,Event(doc.provider_id,kind,number))

def record(account,phone_id,event):
    if not ready():return
    known=frappe.db.get_value(DOCTYPE,{"provider_key":key_for(account,event.call_id)},"name")
    if known and event.correlation and known!=event.correlation:return
    name=known or event.correlation
    if not name:
        if event.destination and frappe.db.exists(DOCTYPE,{"account":account,"phone_id":phone_id,
            "destination":event.destination,"status":["in",["Dispatching","Unknown","Closing"]]}):
            defer_status(account,phone_id,event)
        return
    doc=lock(name)
    if not doc or doc.account!=account or doc.phone_id!=phone_id:return
    # Without provider binding, correlation plus explicit destination is required.
    if event.destination and event.destination!=doc.destination:return
    if not known and event.destination!=doc.destination:return
    if doc.status in ("Reserved","Prepared","Queued"):return
    if not bind(doc,event.call_id):return
    if event.kind in ("ended","failed","rejected"):
        doc.terminate_sent=1
        if doc.status in TERMINAL:save(doc);return
        terminal="Rejected" if event.kind=="rejected" else "Failed" if event.kind=="failed" else "Completed" if doc.connected_at else "Expired"
        finalize(doc,terminal);return
    if doc.status in ("Closing","Unknown",*TERMINAL):
        save(doc);enqueue_cleanup(doc);return
    if not enabled(doc.account) or expired(doc):begin_close(doc,"expired_or_disabled");return
    if event.kind=="answer":
        try:
            if media(doc,"outbound_answer",event.sdp).get("ok") is not True:raise SignalError("Answer unavailable.")
        except Exception:begin_close(doc,"remote_answer");return
        doc.answer_applied=1
        if doc.status not in ("Connected","Held"):doc.status="Connecting"
    elif event.kind=="accepted":
        doc.provider_accepted=1
        if doc.status not in ("Connected","Held"):doc.status="Connecting"
    elif event.kind=="ringing" and doc.status in ("Dispatching","Dialing"):
        doc.status="Ringing"
    save(doc)

def record_change(account,phone_id,value,*,verified_business_id=None):
    """Business-initiated events from the verified ledger boundary.

    Explicitly owned private events must not enter customer outbound
    history. Unknown events retain the existing path. No new provider
    dispatch or pilot activation happens at this boundary.
    """
    from onechat.calling import mobile_provider
    ordinary=ready()
    private=bool(verified_business_id and mobile_provider.ready())
    if not ordinary and not private:return
    for event in parse(value):
        if private and mobile_provider.route(account,phone_id,event,business_id=verified_business_id):
            continue
        if ordinary:record(account,phone_id,event)

@frappe.whitelist(methods=["POST"])
def status(name,token):
    doc=owned_serialized(name,token)
    reconcile_pending(doc)
    doc=owned(name,token)
    if doc.status in TERMINAL or doc.status in ("Closing","Unknown"):return public(doc)
    if expired(doc):begin_close(doc,"lease_expired");return public(doc)
    try:check_scope(doc)
    except Exception:begin_close(doc,"access_revoked");return public(doc)
    if doc.status not in ("Connecting","Connected","Held"):return public(doc)
    from onechat.calling import outbound_attended as transfer
    if getattr(doc,"attended_phase",None) in transfer.LIVE:
        # The original peer can close immediately after signed commit;
        # its old heartbeat must not close or unhold the transferred call.
        if doc.status=="Held":
            deadline(doc,HEARTBEAT);save(doc)
        transfer.wake(doc.name)
        return public(doc)
    try:
        state=media(doc,"status")
        connected=state.get("caller")=="connected" and state.get("agent")=="connected" and state.get("outbound_answered") is True
        if state.get("caller") in ("failed","closed","absent") or state.get("agent") in ("failed","closed","absent"):
            begin_close(doc,"media_lost");return public(doc)
        if doc.status=="Held":
            if state.get("held") is not True:begin_close(doc,"hold_unconfirmed")
            elif connected:deadline(doc,HEARTBEAT);save(doc)
            return public(doc)
        if connected and doc.answer_applied and doc.provider_accepted:
            if doc.status=="Connected" and state.get("held") is True:
                # An uncertain resume/hold may have changed media without a
                # committed row update. Never silently unhold on heartbeat.
                doc.status="Held";deadline(doc,HEARTBEAT);save(doc);return public(doc)
            if doc.status!="Connected":
                if not reverse_valid(doc,admitting=False,allow_ended=True):
                    begin_close(doc,"held_source_unavailable");return public(doc)
                if media(doc,"outbound_enable").get("ok") is not True:return public(doc)
                doc.status="Connected";doc.connected_at=doc.connected_at or now_datetime()
            deadline(doc,HEARTBEAT);save(doc);return public(doc,True)
    except Exception:pass
    return public(doc)

@frappe.whitelist(methods=["POST"])
def command(name,token,op):
    """Explicit hold/resume for the device owning the outbound call.

    A failed or ambiguous hold closes the local media instead of reporting
    silence without evidence. Resume requires both real peers and provider
    acceptance. Mixed admission and resume use the shared agent lock.
    """
    if op not in ("hold","resume"):deny()
    from onechat.workspace.session import require_app_user
    require_app_user()
    reservations.lock_user(frappe.session.user)
    doc=owned(name,token)
    if doc.status not in ("Connected","Held"):return public(doc)
    from onechat.calling import outbound_attended
    outbound_attended.guarded(doc)
    if expired(doc):begin_close(doc,"lease_expired");return public(doc)
    try:check_scope(doc)
    except Exception:begin_close(doc,"access_revoked");return public(doc)
    if op=="resume":
        from onechat.calling.mixed_switch import resume_outbound
        resume_outbound(doc,frappe.session.user,token)
    try:
        state=media(doc,"status")
        if op=="hold":
            if state.get("held") is not True and media(doc,"hold").get("ok") is not True:
                raise SignalError("Hold was not confirmed.")
            if media(doc,"status").get("held") is not True:raise SignalError("Hold was not confirmed.")
            doc.status="Held";deadline(doc,HEARTBEAT);save(doc)
            return public(doc)
        if not (doc.answer_applied and doc.provider_accepted and state.get("caller")=="connected" and state.get("agent")=="connected"):
            return public(doc)
        if media(doc,"outbound_enable").get("ok") is not True or media(doc,"status").get("held") is not False:
            raise SignalError("Resume was not confirmed.")
        doc.status="Connected";deadline(doc,HEARTBEAT);save(doc)
        return public(doc,True)
    except Exception:
        begin_close(doc,"hold_unconfirmed" if op=="hold" else "resume_unconfirmed")
        return public(doc)

@frappe.whitelist(methods=["POST"])
def hangup(name,token):
    doc=owned_serialized(name,token)
    from onechat.calling import outbound_attended
    # An old browser can fire hangup as its peer is detached at commit.
    outbound_attended.guarded(doc)
    if doc.status not in TERMINAL:
        if doc.status in ("Reserved","Prepared","Queued"):
            finalize(doc,"Completed","cancelled_before_dial")
        else:begin_close(doc,"agent_ended")
    return public(doc)

def cleanup(name):
    if not ready():return
    doc=lock(name)
    if not doc or doc.status not in ("Closing","Unknown",*TERMINAL):return
    close_local(doc)
    if doc.provider_id and not doc.terminate_sent:
        try:
            from onechat.calling.meta import send
            account=frappe.get_doc("OneChat Account",doc.account)
            if str(account.phone_id)==doc.phone_id:
                doc.terminate_sent=int(send(account,doc.provider_id,"terminate") is True)
        except Exception:pass
    if doc.status in ("Closing","Unknown") and doc.media_closed and (doc.terminate_sent or (not doc.provider_id and expired(doc))):
        doc.status="Completed" if doc.connected_at else "Expired"
        doc.ended_at=now_datetime()
    if doc.status in ("Closing","Unknown") and expired(doc):
        # Rate-limit cleanup retries. Known provider calls are never silently
        # treated as finished just because the first termination timed out.
        deadline(doc,60)
    save(doc)

def sweep():
    if not ready():return
    rows=frappe.get_all(DOCTYPE,filters={"status":["in",LIVE],"deadline":["<=",now_datetime()]},pluck="name",order_by="deadline asc",limit_page_length=100)
    rows += frappe.get_all(DOCTYPE,filters={"status":["in",TERMINAL],"media_closed":0,"modified":[">=",add_to_date(now_datetime(),minutes=-10)]},pluck="name",limit_page_length=100)
    for name in dict.fromkeys(rows):
        doc=lock(name)
        if doc and doc.status in TERMINAL and not doc.media_closed:
            cleanup(name)
            frappe.db.commit();continue
        if doc and doc.status in LIVE and expired(doc):
            if doc.status in ("Reserved","Prepared","Queued"):
                finalize(doc,"Expired")
            elif doc.status in ("Closing","Unknown"):
                cleanup(name)
            else:begin_close(doc,"lease_expired")
        frappe.db.commit()
