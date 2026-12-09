"""Durable, owner-scoped return of an existing handset call to the browser.

No new provider dial. Existing provider identity is retained until the
signed new media epoch is reconciled. All operations take the existing
agent and parent locks, and every commit/abort intent precedes media I/O.
"""
import json,secrets,time,re
from dataclasses import dataclass,asdict,replace
import frappe
from frappe.utils import now_datetime,cint
from onechat.calling import mobile_race_store as store,mobile_race as race,mobile_media as media,mobile_provider as provider,ledger
from onechat.calling import internal_signal_policy as device
from onechat.calling.signaling import SignalError
from onechat.collaboration.keys import digest

FIELD="return_json"
GATE="onechat_mobile_active_return_pilot"

@dataclass(frozen=True)
class Return:
    epoch:str
    system:str
    whatsapp:str
    previous_epoch:str
    previous_revision:int
    expires:int
    claim:str
    phase:str="prepare"
    def __post_init__(self):
        if not all(race.key(x) for x in (self.epoch,self.system,self.whatsapp,self.previous_epoch)) or len({self.epoch,self.system,self.whatsapp,self.previous_epoch})!=4:
            raise ValueError("Invalid return identities")
        if type(self.previous_revision) is not int or self.previous_revision<1 or type(self.expires) is not int or self.expires<=0 or self.phase not in ("prepare","commit","abort") or not isinstance(self.claim,str) or not re.fullmatch("[a-f0-9]{64}",self.claim):
            raise ValueError("Invalid return state")
    def bind(self):
        return dict(epoch=self.epoch,system=self.system,whatsapp=self.whatsapp,expires=self.expires,source="whatsapp",previous_epoch=self.previous_epoch,previous_revision=self.previous_revision)
    def effect(self,action):
        if action not in ("handoff_commit","handoff_abort"):raise ValueError("Invalid return effect")
        return dict(epoch=self.epoch,endpoint="system",candidate=self.system,revision=1,action=action,
            effect=digest("mobile-effect:v1",self.epoch,1,action,"system",self.system))

def schema():
    return store.ready() and frappe.db.has_column(store.DOCTYPE,FIELD)

def enabled(account):
    from onechat.calling.mobile_runtime import enabled as runtime_enabled
    return frappe.conf.get(GATE) is True and schema() and runtime_enabled(account)

def available():
    from onechat.calling.client import request_voice
    try:return request_voice(frappe.local.site,"configuration-test","handoff-capabilities","capabilities").get("handoff_pilot") is True
    except SignalError:return False

def read(doc):
    raw=doc.get(FIELD)
    if not raw:return None
    if not isinstance(raw,str) or len(raw)>2048:raise ValueError("Invalid return journal")
    return Return(**json.loads(raw))

def save(doc,operation):
    doc.set(FIELD,json.dumps(asdict(operation),separators=(",",":")) if operation else None)
    doc.save(ignore_permissions=True)

def pending(doc):
    return bool(getattr(doc,FIELD,None))

def current_scope(doc,state,op=None):
    from onechat.calling.mobile_parent import exact_parent
    from onechat.calling.agent import visible
    current=exact_parent(doc)
    if not current or current.agent!=doc.agent or current.status!="Connected" or state.phase!="active" or state.active!="whatsapp" or current.agent_device_digest or not visible(current,doc.agent):store.deny()
    if op and (state.epoch!=op.previous_epoch or state.revision!=op.previous_revision or state.whatsapp!=op.whatsapp):store.deny()
    loaded=provider.lock(state.whatsapp)
    if not loaded:store.deny()
    return current,loaded[0]

def authorize(doc,state,op=None):
    if not enabled(doc.account):store.deny()
    current,leg=current_scope(doc,state,op)
    from onechat.calling.mobile_readiness import scope
    value,_=scope(doc.agent,doc.account,doc.endpoint_revision)
    if not value or value[4]!=doc.policy_revision or not value[3]["handoff_requested"] or not value[3]["allow_manual"] or str(value[1].phone_id)!=doc.phone_id or str(value[1].business_id)!=leg.business_id or provider.destination_digest(doc.account,doc.phone_id,value[2])!=leg.destination_digest:
        store.deny()
    if leg.status!="Connecting" or not leg.accepted or not leg.answer_applied:store.deny()
    return current,leg

def eligible(doc,state,current,user):
    # Advisory only, no provider I/O. The request repeats all scope checks.
    if doc.agent!=user or current.agent!=user or state.phase!="active" or state.active!="whatsapp" or current.status!="Connected" or pending(doc) or not enabled(doc.account):return False
    from onechat.collaboration import communication_policy
    prefs,revision=communication_policy.read()
    return bool(prefs["handoff_requested"] and prefs["allow_manual"] and revision==doc.policy_revision)

def owner(name,token,*,start=False):
    from onechat.workspace.session import require_app_user
    require_app_user()
    try:claim=device.claim_digest(token)
    except ValueError:store.deny()
    doc,state,_=store.locked(name,frappe.session.user)
    op=read(doc)
    if op and not secrets.compare_digest(op.claim,claim):store.deny()
    if not start and not op:store.deny()
    return doc,state,op,claim

def invoke(doc,op,action,fields,sdp=None):
    return media.call(frappe.local.site,doc.phone_id,doc.name,action,fields,sdp)

def status(doc,op):
    return invoke(doc,op,"handoff_status",{"epoch":op.epoch})

def final_proof(op,st,action):
    target="system" if action=="handoff_commit" else "whatsapp"
    loser="whatsapp" if target=="system" else "system"
    return (st.get("epoch")==op.epoch and st.get("revision")==1 and st.get("handoff") is False
        and st.get("last_effect")==op.effect(action)["effect"] and st.get("active")==target
        and st.get("isolated")==loser and st.get(loser)=="absent" and st.get("closing") is False
        and st.get("caller")=="connected" and st.get(target)=="connected")

def prepared(op,st):
    return st.get("epoch")==op.epoch and st.get("revision")==0 and st.get("handoff") is True and st.get("active")=="whatsapp" and st.get("closing") is False

def wake(name):
    from onechat.calling.mobile_runtime import wake as enqueue
    enqueue(name)

@frappe.whitelist(methods=["POST"])
def reserve(name,device_token):
    if not schema():store.deny()
    doc,state,op,claim=owner(name,device_token,start=True)
    authorize(doc,state,op)
    if not available():store.deny()
    now=int(time.time())
    if not op:
        op=Return(secrets.token_hex(16),secrets.token_hex(16),state.whatsapp,state.epoch,state.revision,now+45,claim)
        save(doc,op)
    if op.phase!="prepare" or now>=op.expires:store.deny()
    wake(name)
    return {"seconds":op.expires-now}

@frappe.whitelist(methods=["POST"])
def offer(name,device_token,sdp):
    doc,state,op,_=owner(name,device_token)
    authorize(doc,state,op)
    if op.phase!="prepare" or int(time.time())>=op.expires:store.deny()
    try:device.validate_sdp(sdp)
    except ValueError:store.deny()
    if invoke(doc,op,"handoff_bind",op.bind()).get("ok") is not True:raise SignalError("Handoff unavailable.")
    answer=invoke(doc,op,"handoff_browser_offer",dict(epoch=op.epoch,endpoint="system",candidate=op.system,revision=0),sdp).get("sdp")
    if not isinstance(answer,str) or not answer.startswith("v=0"):raise SignalError("Handoff unavailable.")
    return {"sdp":answer}

@frappe.whitelist(methods=["POST"])
def poll(name,device_token):
    # Once the original journal is retired, verify the promoted exact
    # browser claim; never return another user's connected call.
    from onechat.workspace.session import require_app_user
    require_app_user()
    doc,state,_=store.locked(name,frappe.session.user)
    op=read(doc)
    if not op:
        from onechat.calling.agent import visible,public
        current=ledger.lock(name)
        if current and current.agent==frappe.session.user and current.status=="Connected" and visible(current) and state.phase=="closed" and device.matches(current.agent_device_digest,device_token):
            return {"status":"connected","call":public(current)}
        return {"status":"lost"}
    if not device.matches(op.claim,device_token):store.deny()
    if op.phase=="prepare":
        try:
            authorize(doc,state,op)
            st=status(doc,op)
            if int(time.time())<op.expires and prepared(op,st) and st.get("caller")=="connected" and st.get("whatsapp")=="connected" and st.get("system")=="connected" and st.get("system_answered") is True:
                save(doc,replace(op,phase="commit"))
        except (SignalError,frappe.PermissionError):pass
    wake(name)
    return {"status":"waiting" if op.phase!="abort" else "lost"}

@frappe.whitelist(methods=["POST"])
def cancel(name,device_token):
    from onechat.workspace.session import require_app_user
    require_app_user()
    doc,state,_=store.locked(name,frappe.session.user)
    op=read(doc)
    if not op:
        # Cancellation after confirmed promotion is not allowed to tear
        # down the old handset leg or a newer device.
        return {"ok":True}
    if not device.matches(op.claim,device_token):store.deny()
    if op.phase=="prepare":save(doc,replace(op,phase="abort"))
    # A committed-but-ambiguous switch must be reconciled, not reversed.
    wake(name)
    return {"ok":True}

def fail_parent(doc,state,current,leg):
    # Parent is terminal or source has ended. No candidate can revive it.
    if current and current.status not in ledger.FINAL:
        current.status="Completed";current.ended_at=now_datetime()
        from onechat.calling import reservations
        reservations.clear_waiting(current)
        current.save(ignore_permissions=True)
    # Signed close of the exact parent is idempotent. Keep private
    # ownership on transport timeout so recovery can retry.
    try:
        from onechat.calling.client import request_voice
        if request_voice(frappe.local.site,doc.phone_id,doc.media_call_id,"close").get("ok") is not True:return "closing"
    except SignalError:return "closing"
    if leg.status!="Closed":provider.close_intent(leg,"handoff_parent_ended")
    next_state=replace(state,phase="closed",selected="",active="",revision=state.revision+1)
    doc.set(FIELD,None);store.save(doc,next_state,[])
    if current:frappe.enqueue("onechat.calling.ledger.terminate_media",name=current.name,queue="short",enqueue_after_commit=True)
    return "released"

def retire_browser(doc,state,op,current,leg,st):
    if not final_proof(op,st,"handoff_commit"):return "returning"
    # Promote the exact already-selected target before ordinary controls
    # are admitted. A lost response can be reconciled by signed status.
    fields=dict(epoch=op.epoch,revision=1,endpoint="system",candidate=op.system,action="promote",
        effect=digest("mobile-effect:v1",op.epoch,1,"promote","system",op.system))
    try:
        if invoke(doc,op,"mobile_promote",fields).get("ok") is not True:return "returning"
        proof=status(doc,op)
        if not (proof.get("epoch")==op.epoch and proof.get("revision")==1 and proof.get("promoted") is True and proof.get("active")=="system" and proof.get("last_effect")==fields["effect"] and proof.get("system")=="connected" and proof.get("whatsapp")=="absent"):return "returning"
    except SignalError:return "returning"
    return publish_browser(doc,state,op,current,leg)

def publish_browser(doc,state,op,current,leg):
    current.agent_device_digest=op.claim;current.agent_seen_at=now_datetime()
    current.last_handoff_at=current.agent_seen_at;current.handoff_count=cint(current.handoff_count)+1
    current.save(ignore_permissions=True)
    if leg.status!="Closed":provider.close_intent(leg,"handoff_returned")
    next_state=replace(state,phase="closed",selected="",active="",revision=state.revision+1)
    doc.browser_digest=op.claim;doc.set(FIELD,None);store.save(doc,next_state,[])
    frappe.publish_realtime("onechat_voice_incoming",{},user=doc.agent,after_commit=True)
    return "retired"

def restore_source(doc,state,op,leg,current):
    # The provider candidate ID remains unchanged; only its media epoch
    # advances. Preserve correlation for all future signed callbacks.
    leg.epoch=op.epoch;provider.save(leg)
    new=replace(state,epoch=op.epoch,system=op.system,revision=1)
    doc.set(FIELD,None);store.save(doc,new,[])
    current.agent_seen_at=now_datetime();current.save(ignore_permissions=True)
    return "active"

def step(doc,state,current):
    """Called under the existing worker's parent and user locks."""
    op=read(doc)
    if not op:return None
    loaded=provider.lock(state.whatsapp)
    if not loaded:store.deny()
    leg=loaded[0]
    if not current or current.status in ledger.FINAL:return fail_parent(doc,state,current,leg)
    if current.agent!=doc.agent or current.status!="Connected" or current.agent_device_digest:store.deny()
    # Signed status may already reflect a completed effect whose response
    # was lost. Reconcile that before processing any later source event.
    try:st=status(doc,op)
    except SignalError:st={}
    promoted=digest("mobile-effect:v1",op.epoch,1,"promote","system",op.system)
    if op.phase in ("commit","abort") and st.get("epoch")==op.epoch and st.get("revision")==1 and st.get("promoted") is True and st.get("active")=="system" and st.get("last_effect")==promoted and st.get("system")=="connected" and st.get("caller")=="connected" and st.get("whatsapp")=="absent":
        return publish_browser(doc,state,op,current,leg)
    if op.phase in ("commit","abort") and final_proof(op,st,"handoff_commit"):
        return retire_browser(doc,state,op,current,leg,st)
    if st.get("epoch")==op.epoch and st.get("revision")==1 and st.get("active")=="system" and st.get("handoff") is False and (st.get("caller")!="connected" or st.get("system")!="connected"):
        return fail_parent(doc,state,current,leg)
    if leg.status=="Closed":return fail_parent(doc,state,current,leg)
    if final_proof(op,st,"handoff_abort"):
        return restore_source(doc,state,op,leg,current)
    try:authorize(doc,state,op);allowed=True
    except frappe.PermissionError:allowed=False
    if op.phase!="abort" and (not allowed or int(time.time())>=op.expires):
        save(doc,replace(op,phase="abort"));return "returning"
    if op.phase=="prepare":
        # Keep the source heartbeat alive while the replacement negotiates.
        if prepared(op,st) and st.get("caller")=="connected" and st.get("whatsapp")=="connected":
            current.agent_seen_at=now_datetime();current.save(ignore_permissions=True)
        return "returning"
    if op.phase=="abort" and not st:
        # Only a positive exact old-epoch status can prove bind never
        # succeeded. A timeout is not permission to discard the journal.
        try:old=media.status(frappe.local.site,doc.phone_id,doc.name,state.epoch)
        except SignalError:return "returning"
        if old.get("epoch")==state.epoch and old.get("revision")==state.revision and old.get("active")=="whatsapp" and old.get("closing") is False and old.get("handoff") is not True and old.get("whatsapp")=="connected" and old.get("system")=="absent":
            save(doc,None);return "active"
        return "returning"
    if not prepared(op,st):return "returning"
    action="handoff_commit" if op.phase=="commit" else "handoff_abort"
    try:
        invoke(doc,op,"handoff_finish",op.effect(action))
        proof=status(doc,op)
    except SignalError:return "returning"
    if action=="handoff_commit":return retire_browser(doc,state,op,current,leg,proof)
    if final_proof(op,proof,action):return restore_source(doc,state,op,leg,current)
    return "returning"
