"""Durable attended-transfer coordinator for an inbound browser parent.

No provider dial or detach. Source and target user locks are ordered;
consultation, exact device claims and target access are checked before
each activation. An uncertain commit remains reserved until reconciled.
"""
import json,secrets,time
from dataclasses import dataclass,asdict,replace
import frappe
from frappe.utils import now_datetime,cint
from onechat.calling import ledger,reservations as r,internal_sessions as sessions,internal_signal as sig,internal_anchor as anchor,inbound_switch as inbound,internal_pair as pair,internal_signal_policy as device
from onechat.calling.signaling import SignalError
from onechat.collaboration.keys import digest

GATE="onechat_attended_transfer_pilot"
FIELD="attended_json"
PHASE="attended_phase"
TARGET="attended_target"
LIVE=("offered","preparing","commit","abort")

@dataclass(frozen=True)
class Intent:
    source:str
    target:str
    consult:str
    epoch:str
    candidate:str
    source_claim:str
    target_claim:str
    expires:int
    phase:str="offered"
    def __post_init__(self):
        import re
        if not self.source or not self.target or self.source==self.target or len(self.source)>140 or len(self.target)>140 or not sessions.KEY.fullmatch(self.consult) or not all(isinstance(x,str) and re.fullmatch("[a-f0-9]{32}",x) for x in (self.epoch,self.candidate)) or self.epoch==self.candidate or not all(isinstance(x,str) and re.fullmatch("[a-f0-9]{64}",x) for x in (self.source_claim,self.target_claim)) or type(self.expires) is not int or self.expires<=0 or self.phase not in (*LIVE,"completed","cancelled"):
            raise ValueError("Invalid attended transfer")
    def fields(self):
        return dict(epoch=self.epoch,candidate=self.candidate)
    def effect(self,action):
        if action not in ("attended_commit","attended_abort"):raise ValueError("Invalid effect")
        return {**self.fields(),"revision":1,"action":action,"effect":digest("mobile-effect:v1",self.epoch,1,action,"system",self.candidate)}

def schema():
    return frappe.db.table_exists(ledger.CALL) and frappe.db.has_column(ledger.CALL,FIELD)

def enabled():
    from onechat.calling.qualified_features import released
    return released(GATE) and schema() and pair.enabled()

def available():
    from onechat.calling.client import request_voice
    try:return request_voice(frappe.local.site,"configuration-test","attended-capabilities","capabilities").get("attended_pilot") is True
    except SignalError:return False

def read(doc):
    raw=getattr(doc,FIELD,None)
    if not raw:return None
    if not isinstance(raw,str) or len(raw)>2048:raise ValueError("Invalid attended transfer")
    value=Intent(**json.loads(raw))
    if getattr(doc,PHASE,None)!=value.phase or getattr(doc,TARGET,None)!=value.target:raise ValueError("Invalid attended index")
    return value

def save(doc,op):
    doc.set(FIELD,json.dumps(asdict(op),separators=(",",":")))
    doc.set(PHASE,op.phase);doc.set(TARGET,op.target);doc.save(ignore_permissions=True)

def busy(user,exclude=None,locking=False):
    if not schema():return False
    q="select name from `tabOneChat Voice Call` where attended_target=%s and attended_phase in ('offered','preparing','commit','abort')"
    args=(user,)
    if exclude:q+=" and name!=%s";args+=(exclude,)
    if locking:q+=" for update"
    return bool(frappe.db.sql(q,args))

def guarded(doc):
    if getattr(doc,PHASE,None) in LIVE:sessions._deny()

def call(doc,op,action,fields=None,sdp=None):
    from onechat.calling.client import request_voice
    return request_voice(frappe.local.site,doc.phone_id,doc.call_id,action,sdp,mobile=fields or op.fields())

def proof(op,st,action):
    return (st.get("epoch")==op.epoch and st.get("candidate")==op.candidate and st.get("revision")==1 and st.get("action")==action and st.get("effect")==op.effect(action)["effect"]
        and st.get("held") is (action=="attended_abort") and st.get("caller_connected") is True and st.get("agent_connected") is True and st.get("candidate_connected") is False)

def lock_parties(name,actor=None):
    if not schema() or not isinstance(name,str) or not name or len(name)>140:sessions._deny()
    row=frappe.db.get_value(ledger.CALL,name,["agent",TARGET,PHASE,FIELD],as_dict=True)
    old=read(row) if row else None
    if not old or (actor and actor not in (old.source,old.target)):sessions._deny()
    for user in sorted((old.source,old.target)):r.lock_user(user)
    doc=ledger.lock(name);op=read(doc)
    if not op or (op.epoch,op.candidate,op.source,op.target)!=(old.epoch,old.candidate,old.source,old.target) or (doc.status not in ledger.FINAL and doc.agent not in (op.source,op.target)):sessions._deny()
    return doc,op

def target_allowed(doc,op):
    from onechat.calling.agent import individual_transfer_allowed,visible
    return individual_transfer_allowed(doc,op.target) and visible(doc,op.target)

def consult(doc,op,*,held=False,admitting=True):
    from onechat.calling.agent import visible
    from onechat.calling.mixed_switch import outbound_names
    if admitting and not enabled():sessions._deny()
    if doc.agent!=op.source or doc.status!="Held" or not doc.provider_accepted or doc.agent_device_digest!=op.source_claim or not visible(doc,op.source) or not target_allowed(doc,op):sessions._deny()
    inbound.verify_held_digest(doc,op.source,op.source_claim,now_datetime(),admitting=False)
    c,role=sig.locked(op.consult,op.source)
    other="callee" if role=="caller" else "caller"
    if not anchor.anchored(c) or c.status!="Connected" or c.get(other)!=op.target or c.get(role+"_claim")!=op.source_claim or c.get(other+"_claim")!=op.target_claim:sessions._deny()
    for user in (op.source,op.target):
        if pair.names(user)!=[c.name] or outbound_names(user):sessions._deny()
    if [x[0] for x in inbound.active(op.source)]!=[doc.name] or inbound.active(op.target):sessions._deny()
    # Check leases and other private ownership, excluding this attended intent.
    if inbound.other_conflict(op.source,doc.name,now_datetime(),exclude_internal=c.name,exclude_attended=doc.name) or inbound.other_conflict(op.target,doc.name,now_datetime(),exclude_internal=c.name,exclude_attended=doc.name):sessions._deny()
    if held and not c.get(other+"_held"):sessions._deny()
    if not anchor.connected(anchor.control(c,"status"),held=True if held else False):sessions._deny()
    return c

def notify(op):
    for user in (op.source,op.target):
        frappe.publish_realtime("onechat_internal_call",{},user=user,after_commit=True)

def wake(name):
    frappe.enqueue("onechat.calling.attended.recover",name=name,queue="short",job_id="onechat-attended-"+name,deduplicate=True,enqueue_after_commit=True)

@frappe.whitelist(methods=["POST"])
def start(name,consultation,device_token):
    from onechat.calling.agent import guard
    guard();user=frappe.session.user
    if not enabled() or not available() or not isinstance(consultation,str) or not sessions.KEY.fullmatch(consultation):sessions._deny()
    row=frappe.db.get_value(sessions.DOCTYPE,consultation,["caller","callee"],as_dict=True)
    if not row or user not in (row.caller,row.callee):sessions._deny()
    target=row.callee if row.caller==user else row.caller
    for u in sorted((user,target)):r.lock_user(u)
    doc=ledger.lock(name)
    if not doc or doc.agent!=user or not device.matches(doc.agent_device_digest,device_token):sessions._deny()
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
    if not schema():return None
    c,role=sig.locked(consultation,user)
    sig.claim(c,role,device_token,touch=False)
    rows=frappe.get_all(ledger.CALL,filters={TARGET:user,PHASE:["in",list(LIVE)]},fields=["name",FIELD,PHASE,TARGET],limit_page_length=2)
    for row in rows:
        op=read(row)
        if op.consult==c.name and op.target_claim==device.claim_digest(device_token) and int(time.time())<op.expires and op.phase in ("offered","preparing"):
            return {"name":row.name,"phase":op.phase,"remaining_seconds":max(0,op.expires-int(time.time()))}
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
    if call(doc,op,"attended_bind",{**op.fields(),"expires":op.expires}).get("ok") is not True:raise SignalError("Transfer media unavailable.")
    result=call(doc,op,"attended_offer",sdp=sdp)
    if not isinstance(result.get("sdp"),str) or not result["sdp"].startswith("v=0"):raise SignalError("Transfer media unavailable.")
    return {"sdp":result["sdp"]}

@frappe.whitelist(methods=["POST"])
def poll(name,device_token):
    user=sig.actor();doc,op=lock_parties(name,user)
    if user!=op.target or not device.matches(op.target_claim,device_token):sessions._deny()
    if op.phase=="completed":
        from onechat.calling.agent import public,visible
        if doc.agent==user and doc.status=="Connected" and device.matches(doc.agent_device_digest,device_token) and visible(doc,user):return {"status":"connected","call":public(doc)}
        return {"status":"lost"}
    if op.phase in ("abort","cancelled") or doc.status in ledger.FINAL:return {"status":"lost"}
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
    user=sig.actor();doc,op=lock_parties(name,user)
    if not device.matches(op.source_claim if user==op.source else op.target_claim,device_token):sessions._deny()
    if op.phase=="offered":save(doc,replace(op,phase="cancelled"));notify(op)
    elif op.phase=="preparing":
        save(doc,replace(op,phase="abort"));wake(name);notify(op)
    return {"ok":True}

def can_publish(doc,op):
    if not target_allowed(doc,op):return False
    try:
        c,role=sig.locked(op.consult,op.source)
        other="callee" if role=="caller" else "caller"
        return (c.status=="Connected" and anchor.anchored(c) and c.get(other)==op.target and c.get(role+"_claim")==op.source_claim and c.get(other+"_claim")==op.target_claim and bool(c.get(other+"_held")))
    except frappe.PermissionError:return False

def fail_committed(doc,op):
    # The old source may already be detached. Fail closed; never reassign
    # to the previous owner just because its database row still says Held.
    ledger.close_media(doc.name);doc.status="Failed";doc.ended_at=now_datetime()
    save(doc,replace(op,phase="cancelled"));notify(op)
    frappe.enqueue("onechat.calling.ledger.terminate_media",name=doc.name,queue="short",enqueue_after_commit=True)

def publish(doc,op):
    # Commit proven. Do not use a stale consultation as authority to
    # unmute a different target. The held consultation is retired.
    c=sessions._lock(op.consult)
    if c and c.status=="Connected" and {c.caller,c.callee}=={op.source,op.target}:
        sessions._apply(c,"hangup",sessions._role(c,op.source));sig.notice(c)
    doc.agent=op.target;doc.agent_device_digest=op.target_claim
    doc.agent_seen_at=now_datetime();doc.status="Connected";doc.last_transfer_agent=op.source
    doc.queue_user=None;doc.queue_team=None;doc.transfer_count=cint(doc.transfer_count)+1
    save(doc,replace(op,phase="completed"));notify(op)

def terminal(doc):
    return doc.status in ledger.FINAL

def recover(name):
    import sys
    return recover_with(name,sys.modules[__name__])

def recover_with(name, adapter, *, locked=None):
    """Worker: intents committed before media effects, exact proof after."""
    if not adapter.schema():return
    doc,op=locked or adapter.lock_parties(name)
    if op.phase not in LIVE:return
    if adapter.terminal(doc):
        adapter.save(doc,replace(op,phase="cancelled"));adapter.notify(op);return
    try:st=adapter.call(doc,op,"attended_status")
    except SignalError:st={}
    if op.phase in ("commit","abort") and proof(op,st,"attended_commit"):
        # A late success must be reconciled, not rolled back to a detached source.
        if not adapter.can_publish(doc,op):adapter.fail_committed(doc,op)
        else:adapter.publish(doc,op)
        return
    if proof(op,st,"attended_abort"):
        adapter.save(doc,replace(op,phase="cancelled"));adapter.notify(op);return
    if op.phase=="offered":
        if not adapter.enabled() or int(time.time())>=op.expires:adapter.save(doc,replace(op,phase="cancelled"));adapter.notify(op)
        return
    if op.phase!="abort":
        try:adapter.consult(doc,op,held=True);valid=True
        except (SignalError,frappe.PermissionError):valid=False
        if not valid or int(time.time())>=op.expires:
            adapter.save(doc,replace(op,phase="abort"));return
    if op.phase=="preparing":return
    if not st:
        # A transport timeout is never absence. Only an explicit signed
        # unbound/nonmatching proof with the original held source releases.
        if op.phase=="abort":
            try:probe=adapter.call(doc,op,"attended_probe")
            except SignalError:return
            if probe.get("present") is True and probe.get("bound") is False and probe.get("matching") is False and probe.get("held") is True and probe.get("caller_connected") is True and probe.get("agent_connected") is True:
                adapter.save(doc,replace(op,phase="cancelled"));adapter.notify(op)
        return
    if st.get("epoch")!=op.epoch or st.get("candidate")!=op.candidate or st.get("revision")!=0:return
    action="attended_commit" if op.phase=="commit" else "attended_abort"
    try:
        adapter.call(doc,op,"attended_finish",op.effect(action))
        result=adapter.call(doc,op,"attended_status")
    except SignalError:return
    if proof(op,result,action):
        if action=="attended_commit":
            if adapter.can_publish(doc,op):adapter.publish(doc,op)
            else:adapter.fail_committed(doc,op)
        else:adapter.save(doc,replace(op,phase="cancelled"));adapter.notify(op)

def sweep():
    if not schema():return
    for name in frappe.get_all(ledger.CALL,filters={PHASE:["in",list(LIVE)]},pluck="name",order_by="modified asc",limit_page_length=50):wake(name)
