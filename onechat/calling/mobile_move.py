"""Default-off active browser -> handset for an ordinary inbound parent.

Keep the existing browser audible through provider preparation. A committed
intent and exact device proof fence all provider sends and media effects.
Prior terminal legs remain immutable; rollover requires confirmed cleanup.
"""
import json,secrets,time
from dataclasses import dataclass,asdict,replace
import frappe
from frappe.utils import now_datetime,cint
from onechat.calling import mobile_race_store as store,mobile_race as race,mobile_media as media,mobile_provider as provider,ledger,reservations
from onechat.calling import internal_signal_policy as device
from onechat.calling.signaling import SignalError
from onechat.collaboration.keys import digest

FIELD="move_json"
GATE="onechat_mobile_active_move_pilot"

@dataclass(frozen=True)
class Move:
    phase:str="prepare"
    previous_epoch:str=""
    previous_revision:int=0
    def __post_init__(self):
        if self.phase not in ("prepare","commit","abort") or (self.previous_epoch and not race.key(self.previous_epoch)) or type(self.previous_revision) is not int or self.previous_revision<0 or (not self.previous_epoch and self.previous_revision):raise ValueError("Invalid move intent")

def read(doc):
    raw=getattr(doc,FIELD,None)
    if not raw:return None
    if not isinstance(raw,str) or len(raw)>256:raise ValueError("Invalid move intent")
    return Move(**json.loads(raw))

def save(doc,op):
    doc.set(FIELD,json.dumps(asdict(op),separators=(",",":")) if op else None)
    doc.save(ignore_permissions=True)

def schema():
    return provider.ready() and frappe.db.has_column(store.DOCTYPE,FIELD)

def enabled(account):
    from onechat.calling.mobile_runtime import enabled as runtime_enabled
    return frappe.conf.get(GATE) is True and schema() and runtime_enabled(account)

def capability(current,user):
    # Advisory owner-only check, not a provider permission grant.
    if not current or current.agent!=user or current.status!="Connected" or not getattr(current,"provider_accepted",False) or not getattr(current,"agent_device_digest",None) or not enabled(current.account):return False
    from onechat.collaboration import communication_policy
    prefs,_=communication_policy.read()
    return bool(prefs["handoff_requested"] and prefs["allow_manual"] and history_clear(current.name))

def history_clear(parent):
    # Closed but unconfirmed provider legs must never be overwritten.
    row=frappe.db.get_value(store.DOCTYPE,parent,["phase","move_json","return_json"],as_dict=True)
    if row and (row.phase!="closed" or row.move_json or row.return_json):return False
    if frappe.db.exists(provider.DOCTYPE,{"parent_call":parent,"status":["!=","Closed"]}):return False
    if frappe.db.exists(provider.DOCTYPE,{"parent_call":parent,"terminate_confirmed":0}):return False
    return frappe.db.count(provider.DOCTYPE,{"parent_call":parent})<4

def source(doc,state):
    from onechat.calling.agent import visible
    from onechat.calling.mobile_parent import exact_parent
    current=exact_parent(doc)
    if not current or current.agent!=doc.agent or current.status!="Connected" or state.phase!="active" or state.active!="system" or not doc.browser_digest or current.agent_device_digest!=doc.browser_digest or not visible(current,doc.agent):store.deny()
    return current

def scope(doc,state):
    if not enabled(doc.account):store.deny()
    current=source(doc,state)
    from onechat.calling.mobile_readiness import scope as ready
    value,_=ready(doc.agent,doc.account,doc.endpoint_revision)
    if not value or value[4]!=doc.policy_revision or not value[3]["handoff_requested"] or not value[3]["allow_manual"] or str(value[1].phone_id)!=doc.phone_id or str(current.peer)==value[2]:store.deny()
    if current.contact and frappe.db.get_value("OneChat Contact",current.contact,"wa_number")==value[2]:store.deny()
    return value[1],value[2]

def dispatchable(doc,state,leg):
    op=read(doc)
    return bool(op and op.phase=="prepare" and int(time.time())<state.expires and not provider.expired(leg) and enabled(doc.account))

def bind(doc,state):
    op=read(doc)
    return media.call(frappe.local.site,doc.phone_id,doc.name,"handoff_bind",
        dict(epoch=state.epoch,system=state.system,whatsapp=state.whatsapp,expires=state.expires,source="system",previous_epoch=op.previous_epoch,previous_revision=op.previous_revision))

def negotiate(doc,state,sdp=None):
    return media.call(frappe.local.site,doc.phone_id,doc.name,"handoff_mobile_answer" if sdp is not None else "handoff_mobile_offer",
        dict(epoch=state.epoch,endpoint="whatsapp",candidate=state.whatsapp,revision=0),sdp)

def status(doc,state):
    return media.call(frappe.local.site,doc.phone_id,doc.name,"handoff_status",{"epoch":state.epoch})

def effect(state,action):
    return dict(epoch=state.epoch,endpoint="whatsapp",candidate=state.whatsapp,revision=1,action=action,
        effect=digest("mobile-effect:v1",state.epoch,1,action,"whatsapp",state.whatsapp))

def proof(state,st,action):
    target="whatsapp" if action=="handoff_commit" else "system";loser="system" if target=="whatsapp" else "whatsapp"
    return (st.get("epoch")==state.epoch and st.get("revision")==1 and st.get("handoff") is False and st.get("last_effect")==effect(state,action)["effect"] and st.get("active")==target and st.get("isolated")==loser and st.get(loser)=="absent" and st.get("closing") is False and st.get("caller")=="connected" and st.get(target)=="connected")

def prepared(state,st):
    return st.get("epoch")==state.epoch and st.get("revision")==0 and st.get("handoff") is True and st.get("active")=="system" and st.get("closing") is False

def wake(name):
    from onechat.calling.mobile_runtime import wake as enqueue
    enqueue(name)

@frappe.whitelist(methods=["POST"])
def start(name,device_token):
    from onechat.workspace.session import require_app_user
    from onechat.calling import inbound_switch,mobile_return,mobile_readiness
    from onechat.calling.agent import visible
    require_app_user()
    user=frappe.session.user
    reservations.lock_user(user)
    current=ledger.lock(name)
    if not capability(current,user) or not visible(current,user) or not device.matches(current.agent_device_digest,device_token):store.deny()
    if [r[0] for r in inbound_switch.active(user)]!=[name] or inbound_switch.other_conflict(user,name,now_datetime()):store.deny()
    if not history_clear(name):store.deny()
    value,_=mobile_readiness.scope(user,current.account)
    if not value or not value[3]["handoff_requested"] or not value[3]["allow_manual"]:store.deny()
    if not mobile_return.available():store.deny()
    try:st=ledger.control(current,"status")
    except SignalError:store.deny()
    if st.get("caller")!="connected" or st.get("agent")!="connected" or st.get("held") is not False or st.get("outbound") is not False:store.deny()
    now=int(time.time())
    state=race.RaceState(secrets.token_hex(16),secrets.token_hex(16),secrets.token_hex(16),now+45,1,"active","system","system")
    try:op=Move("prepare",st.get("handoff_origin_epoch",""),st.get("handoff_origin_revision",0))
    except ValueError:store.deny()
    values=dict(doctype=store.DOCTYPE,parent_call=name,agent=user,account=current.account,phone_id=str(current.phone_id),media_call_id=current.call_id,
        endpoint_revision=int(value[0].revision),policy_revision=value[4],browser_digest=current.agent_device_digest,revision=state.revision,phase=state.phase,state_json=store.encode(state),effects_json="[]",move_json=json.dumps(asdict(op)),return_json=None,lease_digest=None,schedule_json=None)
    if frappe.db.exists(store.DOCTYPE,name):
        doc=frappe.get_doc(store.DOCTYPE,name,for_update=True)
        if doc.phase!="closed" or doc.account!=current.account or doc.phone_id!=str(current.phone_id) or doc.media_call_id!=current.call_id:store.deny()
        doc.update(values);doc.save(ignore_permissions=True)
    else:
        doc=frappe.get_doc(values);doc.insert(ignore_permissions=True)
    account,number=scope(doc,state)
    if provider.outbound_collision(state.whatsapp):store.deny()
    leg=frappe.get_doc(dict(doctype=provider.DOCTYPE,candidate=state.whatsapp,parent_call=name,agent=user,account=doc.account,phone_id=doc.phone_id,business_id=str(account.business_id),epoch=state.epoch,endpoint_revision=doc.endpoint_revision,policy_revision=doc.policy_revision,destination_digest=provider.destination_digest(doc.account,doc.phone_id,number),status="Reserved"))
    provider.deadline(leg,45);leg.insert(ignore_permissions=True)
    current.agent_seen_at=now_datetime();current.save(ignore_permissions=True)
    wake(name)
    return {"status":"preparing","seconds":45}

def own(name,token):
    from onechat.workspace.session import require_app_user
    require_app_user()
    doc,state,_=store.locked(name,frappe.session.user)
    if not device.matches(doc.browser_digest,token):store.deny()
    return doc,state,read(doc)

@frappe.whitelist(methods=["POST"])
def poll(name,device_token):
    doc,state,op=own(name,device_token)
    if op:return {"status":"preparing" if op.phase=="prepare" else "switching" if op.phase=="commit" else "restoring"}
    from onechat.calling.agent import visible
    current=ledger.lock(name)
    if not current or current.agent!=doc.agent or not visible(current,doc.agent) or current.status!="Connected":return {"status":"ended"}
    if state.phase=="active" and state.active=="whatsapp" and not current.agent_device_digest:return {"status":"handset"}
    if state.phase=="closed" and device.matches(current.agent_device_digest,device_token):return {"status":"browser"}
    return {"status":"unconfirmed"}

@frappe.whitelist(methods=["POST"])
def cancel(name,device_token):
    doc,state,op=own(name,device_token)
    if op and op.phase=="prepare":save(doc,replace(op,phase="abort"))
    wake(name)
    return {"ok":True}

def route_candidate(leg,doc,state,event):
    if leg.status in provider.CLEANUP or (read(doc).phase=="commit" and leg.status=="Connecting" and leg.accepted and leg.answer_applied):
        provider.save(leg);return True
    if not dispatchable(doc,state,leg):
        provider.close_intent(leg,"late_callback");wake(doc.name);return True
    try:provider.identity(leg,doc,state)
    except Exception:provider.close_intent(leg,"scope_changed");wake(doc.name);return True
    if event.kind=="answer":
        try:
            if negotiate(doc,state,event.sdp).get("ok") is not True:raise SignalError("Answer failed")
        except Exception:provider.close_intent(leg,"answer_failed");wake(doc.name);return True
        leg.answer_applied=1;leg.status="Connecting"
    elif event.kind=="accepted":leg.accepted=1;leg.status="Connecting"
    elif event.kind=="ringing" and leg.status in ("Dispatching","Dialing"):leg.status="Ringing"
    provider.save(leg);wake(doc.name);return True

def publish_handset(doc,state,current,leg):
    current.agent_device_digest=None;current.agent_seen_at=now_datetime()
    current.last_handoff_at=current.agent_seen_at;current.handoff_count=cint(current.handoff_count)+1
    current.save(ignore_permissions=True)
    new=replace(state,revision=1,selected="whatsapp",active="whatsapp")
    doc.set(FIELD,None);store.save(doc,new,[])
    frappe.publish_realtime("onechat_voice_incoming",{},user=doc.agent,after_commit=True)
    return "active"

def restore(doc,state,current,leg,st=None):
    if st is not None:
        fields=dict(epoch=state.epoch,endpoint="system",candidate=state.system,revision=1,action="promote",
            effect=digest("mobile-effect:v1",state.epoch,1,"promote","system",state.system))
        try:
            if media.call(frappe.local.site,doc.phone_id,doc.name,"mobile_promote",fields).get("ok") is not True:return "moving"
            confirmed=status(doc,state)
        except SignalError:return "moving"
        if not (confirmed.get("epoch")==state.epoch and confirmed.get("revision")==1 and confirmed.get("promoted") is True and confirmed.get("last_effect")==fields["effect"] and confirmed.get("active")=="system" and confirmed.get("system")=="connected" and confirmed.get("whatsapp")=="absent"):return "moving"
    if leg.status!="Closed":provider.close_intent(leg,"handoff_cancelled")
    current.agent_seen_at=now_datetime();current.save(ignore_permissions=True)
    doc.set(FIELD,None);store.save(doc,replace(state,phase="closed",selected="",active="",revision=state.revision+1),[])
    return "retired"

def fail_parent(doc,state,current,leg):
    # Only a positive signed close frees the journal.
    from onechat.calling.client import request_voice
    try:
        if request_voice(frappe.local.site,doc.phone_id,doc.media_call_id,"close").get("ok") is not True:return "moving"
    except SignalError:return "moving"
    if current and current.status not in ledger.FINAL:
        current.status="Completed";current.ended_at=now_datetime();reservations.clear_waiting(current);current.save(ignore_permissions=True)
    if leg.status!="Closed":provider.close_intent(leg,"handoff_parent_ended")
    doc.set(FIELD,None);store.save(doc,replace(state,phase="closed",selected="",active="",revision=state.revision+1),[])
    if current:frappe.enqueue("onechat.calling.ledger.terminate_media",name=current.name,queue="short",enqueue_after_commit=True)
    return "released"

def step(doc,state,current):
    op=read(doc)
    loaded=provider.lock(state.whatsapp)
    if not loaded:store.deny()
    leg=loaded[0]
    if not current or current.status in ledger.FINAL:return fail_parent(doc,state,current,leg)
    if current.agent!=doc.agent or current.agent_device_digest!=doc.browser_digest:store.deny()
    try:source(doc,state)
    except frappe.PermissionError:return fail_parent(doc,state,current,leg)
    try:st=status(doc,state)
    except SignalError:st={}
    if op.phase in ("commit","abort") and proof(state,st,"handoff_commit"):
        if leg.status!="Connecting" or not leg.accepted or not leg.answer_applied:return fail_parent(doc,state,current,leg)
        return publish_handset(doc,state,current,leg)
    if proof(state,st,"handoff_abort"):return restore(doc,state,current,leg,st)
    promoted=digest("mobile-effect:v1",state.epoch,1,"promote","system",state.system)
    if op.phase=="abort" and st.get("epoch")==state.epoch and st.get("promoted") is True and st.get("revision")==1 and st.get("last_effect")==promoted and st.get("system")=="connected" and st.get("whatsapp")=="absent":
        return restore(doc,state,current,leg)
    try:account,number=provider.identity(leg,doc,state);allowed=True
    except Exception:allowed=False
    if op.phase!="abort" and (not allowed or int(time.time())>=state.expires or leg.status in provider.CLEANUP):
        save(doc,replace(op,phase="abort"));return "moving"
    if op.phase=="prepare":
        if leg.status=="Reserved":
            from onechat.calling.mobile_runtime import enqueue_dispatch
            enqueue_dispatch(leg.name)
        elif leg.status=="Connecting" and leg.accepted and leg.answer_applied and leg.provider_id and prepared(state,st) and st.get("caller")=="connected" and st.get("system")=="connected" and st.get("whatsapp")=="connected" and st.get("answered") is True:
            from onechat.calling.mobile_readiness import provider_check
            if provider_check(account,number).get("can_call") is True and int(time.time())<state.expires:
                save(doc,replace(op,phase="commit"))
        return "moving"
    if op.phase=="abort" and not st:
        try:
            probe=media.probe(frappe.local.site,doc.phone_id,doc.name,state.epoch)
            ordinary=ledger.control(current,"status")
        except SignalError:return "moving"
        if probe.get("present") is True and probe.get("bound") is False and probe.get("matching") is False and ordinary.get("caller")=="connected" and ordinary.get("agent")=="connected" and ordinary.get("held") is False and ordinary.get("handoff_origin_epoch","")==op.previous_epoch and ordinary.get("handoff_origin_revision",0)==op.previous_revision:
            return restore(doc,state,current,leg)
        return "moving"
    if not prepared(state,st):return "moving"
    action="handoff_commit" if op.phase=="commit" else "handoff_abort"
    if action=="handoff_commit":
        from onechat.calling.mobile_readiness import provider_check
        if not allowed or provider_check(account,number).get("can_call") is not True or int(time.time())>=state.expires:
            save(doc,replace(op,phase="abort"));return "moving"
    try:
        media.call(frappe.local.site,doc.phone_id,doc.name,"handoff_finish",effect(state,action))
        st=status(doc,state)
    except SignalError:return "moving"
    if action=="handoff_commit" and proof(state,st,action):
        if leg.status!="Connecting" or not leg.accepted or not leg.answer_applied:return fail_parent(doc,state,current,leg)
        return publish_handset(doc,state,current,leg)
    if action=="handoff_abort" and proof(state,st,action):return restore(doc,state,current,leg,st)
    return "moving"
