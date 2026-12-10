"""Durable attended-transfer coordinator for a business-initiated browser call.

No provider dial or detach. Source and target user locks are ordered;
consultation, exact device claims and target access are checked before
each activation. An uncertain commit remains reserved until reconciled.
"""
import json,secrets,time
from dataclasses import asdict,replace
import frappe
from frappe.utils import now_datetime,cint
from onechat.calling import reservations as r,internal_sessions as sessions,internal_signal as sig,internal_anchor as anchor,inbound_switch as inbound,internal_pair as pair,internal_signal_policy as device
from onechat.calling.signaling import SignalError

GATE="onechat_attended_transfer_pilot"
FIELD="attended_json"
PHASE="attended_phase"
TARGET="attended_target"
LIVE=("offered","preparing","commit","abort")

from onechat.calling import outbound_attempts as out, outbound_preflight as preflight, mixed_switch as mixed
from onechat.calling.attended import Intent, read, notify, recover_with

def schema():
    return frappe.db.table_exists(out.DOCTYPE) and all(frappe.db.has_column(out.DOCTYPE,f) for f in (FIELD,PHASE,TARGET,"transfer_count"))

def enabled():
    from onechat.calling.qualified_features import released
    return released(GATE) and schema() and pair.enabled()

def available():
    from onechat.calling.client import request_voice
    try:return request_voice(frappe.local.site,"configuration-test","attended-capabilities","capabilities").get("outbound_attended") is True
    except SignalError:return False

def save(doc,op):
    doc.set(FIELD,json.dumps(asdict(op),separators=(",",":")))
    doc.set(PHASE,op.phase);doc.set(TARGET,op.target);out.save(doc)

def busy(user,exclude=None,locking=False):
    if not schema():return False
    q="select name from `tabOneChat Outbound Attempt` where attended_target=%s and attended_phase in ('offered','preparing','commit','abort')"
    args=(user,)
    if exclude:q+=" and name!=%s";args+=(exclude,)
    if locking:q+=" for update"
    return bool(frappe.db.sql(q,args))

def guarded(doc):
    if getattr(doc,PHASE,None) in LIVE:sessions._deny()

def call(doc,op,action,fields=None,sdp=None):
    from onechat.calling.client import request_voice
    return request_voice(frappe.local.site,doc.phone_id,"out-"+doc.name,action,sdp,mobile=fields or op.fields())

def lock_parties(name,actor=None):
    if not schema() or not isinstance(name,str) or not name or len(name)>140:sessions._deny()
    row=frappe.db.get_value(out.DOCTYPE,name,["agent",TARGET,PHASE,FIELD],as_dict=True)
    old=read(row) if row else None
    if not old or (actor and actor not in (old.source,old.target)):sessions._deny()
    for user in sorted((old.source,old.target)):r.lock_user(user)
    doc=out.lock(name);op=read(doc)
    if not op or (op.epoch,op.candidate,op.source,op.target)!=(old.epoch,old.candidate,old.source,old.target) or (doc.status not in out.TERMINAL and doc.agent not in (op.source,op.target)):sessions._deny()
    return doc,op

def scope_allowed(doc,user):
    try:
        if doc.agent==user and out.accepted_route(doc):
            return bool(out.live_destination(doc,user))
        account,number=preflight.scope(doc.account,doc.contact,user=user)
        return out.enabled(doc.account) and str(account.phone_id)==doc.phone_id and number==doc.destination
    except (SignalError,frappe.PermissionError,ValueError):
        return False

def target_allowed(doc,op):
    from onechat.calling.agent import individual_transfer_allowed
    if not individual_transfer_allowed(doc,op.target):return False
    # This does not authorize a new dial: the original accepted provider
    # call and destination must be preserved, and consultation is consented.
    if not (doc.status=="Held" and doc.provider_accepted and doc.answer_applied and doc.provider_id and not doc.media_closed):return False
    try:return bool(out.live_destination(doc,op.target))
    except (SignalError,frappe.PermissionError,ValueError):return False

def consult(doc,op,*,held=False,admitting=True):
    if admitting and not enabled():sessions._deny()
    if (doc.agent!=op.source or doc.status!="Held" or not doc.provider_accepted or not doc.answer_applied
        or doc.media_closed or out.expired(doc) or doc.device_digest!=op.source_claim
        or not scope_allowed(doc,op.source) or not target_allowed(doc,op)):sessions._deny()
    st=out.media(doc,"status")
    if not (st.get("outbound") is True and st.get("outbound_answered") is True
        and st.get("held") is True and st.get("caller")=="connected" and st.get("agent")=="connected"):sessions._deny()
    c,role=sig.locked(op.consult,op.source)
    other="callee" if role=="caller" else "caller"
    if not anchor.anchored(c) or c.status!="Connected" or c.get(other)!=op.target or c.get(role+"_claim")!=op.source_claim or c.get(other+"_claim")!=op.target_claim:sessions._deny()
    if pair.names(op.source)!=[c.name] or pair.names(op.target)!=[c.name] or mixed.outbound_names(op.source)!=[doc.name] or mixed.outbound_names(op.target):sessions._deny()
    if inbound.active(op.source) or inbound.active(op.target):sessions._deny()
    for user in (op.source,op.target):
        if inbound.other_conflict(user,"",now_datetime(),exclude_outbound=doc.name,exclude_internal=c.name,exclude_outbound_attended=doc.name):sessions._deny()
    if held and not c.get(other+"_held"):sessions._deny()
    if not anchor.connected(anchor.control(c,"status"),held=held):sessions._deny()
    return c

def wake(name):
    frappe.enqueue("onechat.calling.outbound_attended.recover",name=name,queue="short",job_id="onechat-out-attended-"+name,deduplicate=True,enqueue_after_commit=True)

@frappe.whitelist(methods=["POST"])
def start(name,consultation,device_token):
    from onechat.calling.agent import guard
    guard();user=frappe.session.user
    if not enabled() or not available() or not isinstance(consultation,str) or not sessions.KEY.fullmatch(consultation):sessions._deny()
    row=frappe.db.get_value(sessions.DOCTYPE,consultation,["caller","callee"],as_dict=True)
    if not row or user not in (row.caller,row.callee):sessions._deny()
    target=row.callee if row.caller==user else row.caller
    for u in sorted((user,target)):r.lock_user(u)
    doc=out.lock(name)
    if not doc or doc.agent!=user or not device.matches(doc.device_digest,device_token):sessions._deny()
    old=read(doc)
    if old and old.phase in LIVE:
        if old.source==user and old.consult==consultation and old.source_claim==device.claim_digest(device_token):return {"phase":old.phase}
        sessions._deny()
    c,role=sig.locked(consultation,user)
    other="callee" if role=="caller" else "caller"
    if c.get(other)!=target or not c.get(other+"_claim"):sessions._deny()
    op=Intent(user,target,c.name,secrets.token_hex(16),secrets.token_hex(16),device.claim_digest(device_token),c.get(other+"_claim"),int(time.time())+75)
    consult(doc,op)
    save(doc,op);notify(op);wake(name)
    return {"phase":"offered"}

@frappe.whitelist(methods=["POST"])
def incoming(consultation,device_token):
    user=sig.actor()
    if not enabled():return None
    c,role=sig.locked(consultation,user)
    sig.claim(c,role,device_token,touch=False)
    rows=frappe.get_all(out.DOCTYPE,filters={TARGET:user,PHASE:["in",list(LIVE)]},fields=["name",FIELD,PHASE,TARGET],limit_page_length=2)
    for row in rows:
        op=read(row)
        if c.status=="Connected" and anchor.anchored(c) and op.consult==c.name and op.target_claim==device.claim_digest(device_token) and int(time.time())<op.expires and op.phase in ("offered","preparing"):
            return {"name":row.name,"kind":"outbound","phase":op.phase,"remaining_seconds":max(0,op.expires-int(time.time()))}
    return None

@frappe.whitelist(methods=["POST"])
def reserve(name,device_token):
    user=sig.actor();doc,op=lock_parties(name,user)
    if user!=op.target or not device.matches(op.target_claim,device_token) or op.phase not in ("offered","preparing") or int(time.time())>=op.expires:sessions._deny()
    consult(doc,op,held=True)
    if op.phase=="offered":save(doc,replace(op,phase="preparing"));notify(op)
    wake(name)
    return {"seconds":max(0,op.expires-int(time.time()))}

@frappe.whitelist(methods=["POST"])
def offer(name,device_token,sdp):
    user=sig.actor();doc,op=lock_parties(name,user)
    if user!=op.target or not device.matches(op.target_claim,device_token) or op.phase!="preparing" or int(time.time())>=op.expires:sessions._deny()
    consult(doc,op,held=True)
    try:device.validate_sdp(sdp)
    except ValueError:sessions._deny()
    if not any(" typ relay" in line for line in sdp.splitlines() if line.startswith("a=candidate:")):sessions._deny()
    if call(doc,op,"attended_bind",{**op.fields(),"expires":op.expires}).get("ok") is not True:raise SignalError("Transfer media unavailable.")
    result=call(doc,op,"attended_offer",sdp=sdp)
    if not isinstance(result.get("sdp"),str) or not result["sdp"].startswith("v=0"):raise SignalError("Transfer media unavailable.")
    return {"sdp":result["sdp"]}

@frappe.whitelist(methods=["POST"])
def poll(name,device_token):
    user=sig.actor();doc,op=lock_parties(name,user)
    if user!=op.target or not device.matches(op.target_claim,device_token):sessions._deny()
    if op.phase=="completed":
        if doc.agent==user and doc.status=="Connected" and device.matches(doc.device_digest,device_token) and scope_allowed(doc,user):return {"status":"connected","call":out.public(doc,True)}
        return {"status":"lost"}
    if op.phase in ("abort","cancelled") or doc.status in ("Closing","Unknown",*out.TERMINAL):return {"status":"lost"}
    if op.phase=="preparing":
        consult(doc,op,held=True)
        try:st=call(doc,op,"attended_status")
        except SignalError:st={}
        if st.get("epoch")==op.epoch and st.get("candidate")==op.candidate and st.get("revision")==0 and st.get("held") is True and st.get("caller_connected") is True and st.get("agent_connected") is True and st.get("candidate_connected") is True:
            save(doc,replace(op,phase="commit"))
    wake(name)
    return {"status":"waiting"}

@frappe.whitelist(methods=["POST"])
def cancel(name,device_token):
    from onechat.workspace.session import require_app_user
    require_app_user();user=frappe.session.user;doc,op=lock_parties(name,user)
    if not device.matches(op.source_claim if user==op.source else op.target_claim,device_token):sessions._deny()
    if op.phase=="offered":save(doc,replace(op,phase="cancelled"));notify(op)
    elif op.phase=="preparing":
        save(doc,replace(op,phase="abort"));wake(name);notify(op)
    elif op.phase=="commit":
        # A committed media effect may already exist. Reconcile before
        # any attempt to close or return ownership.
        wake(name)
    elif op.phase=="completed" and user==op.target and doc.agent==user and doc.device_digest==op.target_claim and doc.status in ("Connected","Held"):
        out.begin_close(doc,"agent_ended")
    return {"ok":True}

def can_publish(doc,op):
    if (doc.agent!=op.source or doc.status!="Held" or doc.device_digest!=op.source_claim
        or not doc.provider_accepted or not doc.answer_applied or doc.media_closed
        or not scope_allowed(doc,op.source) or not target_allowed(doc,op)):return False
    try:
        c,role=sig.locked(op.consult,op.source)
        other="callee" if role=="caller" else "caller"
        if not (c.status=="Connected" and anchor.anchored(c) and c.get(other)==op.target and c.get(role+"_claim")==op.source_claim and c.get(other+"_claim")==op.target_claim and bool(c.get(other+"_held"))):return False
        if pair.names(op.source)!=[c.name] or pair.names(op.target)!=[c.name] or mixed.outbound_names(op.source)!=[doc.name] or mixed.outbound_names(op.target):return False
        if inbound.active(op.source) or inbound.active(op.target):return False
        return not any(inbound.other_conflict(u,"",now_datetime(),exclude_outbound=doc.name,exclude_internal=c.name,exclude_outbound_attended=doc.name) for u in (op.source,op.target))
    except (SignalError,frappe.PermissionError):return False

def fail_committed(doc,op):
    # Keep both users reserved while closure is uncertain.
    out.begin_close(doc,"attended_access_revoked")
    if doc.media_closed:
        save(doc,replace(op,phase="cancelled"));notify(op)

def publish(doc,op):
    c=sessions._lock(op.consult)
    if c and c.status=="Connected" and {c.caller,c.callee}=={op.source,op.target}:
        sessions._apply(c,"hangup",sessions._role(c,op.source));sig.notice(c)
    doc.agent=op.target;doc.device_digest=op.target_claim
    doc.status="Connected";doc.transfer_count=cint(doc.transfer_count)+1
    doc.held_internal=None;doc.held_inbound=None
    out.deadline(doc,out.HEARTBEAT)
    save(doc,replace(op,phase="completed"));notify(op)

def terminal(doc):
    # A terminal provider callback can race a media commit. Only confirmed
    # local media closure can release the receiving agent's reservation.
    return doc.status in out.TERMINAL and bool(doc.media_closed)

def recover(name):
    import sys
    if not schema():return
    doc,op=lock_parties(name)
    if op.phase not in LIVE:return
    if doc.status in ("Closing","Unknown",*out.TERMINAL):
        if doc.media_closed:
            save(doc,replace(op,phase="cancelled"));notify(op)
        return
    recover_with(name,sys.modules[__name__],locked=(doc,op))
    # Signed absence of the entire original media session is not a
    # successful transfer or a resumable hold. Close the provider parent;
    # never keep extending the original lease after sidecar loss.
    if getattr(doc,PHASE,None)=="abort" and doc.status=="Held":
        try:probe=call(doc,op,"attended_probe")
        except SignalError:return
        if probe.get("present") is False and probe.get("bound") is False and probe.get("matching") is False:
            fail_committed(doc,op)

def sweep():
    if not schema():return
    for name in frappe.get_all(out.DOCTYPE,filters={PHASE:["in",list(LIVE)]},pluck="name",order_by="modified asc",limit_page_length=50):wake(name)
