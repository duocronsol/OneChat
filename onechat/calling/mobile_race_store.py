"""Transactional parent-scoped mobile endpoint race journal.

Internal foundation only: no whitelisted method, scheduler, dispatch or
media side effects. This is NOT an activation adapter. The caller must
supply trusted provider/media proof, never request body booleans.
"""
import json
import secrets
import time
from dataclasses import asdict
import frappe
from frappe import _
from onechat.calling import mobile_race as race,reservations
from onechat.collaboration.keys import digest
from onechat.calling.mobile_ring_schedule import Schedule

DOCTYPE="OneChat Mobile Call Race"
MAX_JSON=4096
IVR_CLEANUP_SECONDS=5

def deny():
    frappe.throw(_("Mobile call arbitration is unavailable."),frappe.PermissionError)

def ready():
    return frappe.db.table_exists(DOCTYPE)

def encode(state):
    return json.dumps(asdict(state),separators=(",",":"),sort_keys=True)

def decode(value):
    if not isinstance(value,str) or len(value)>MAX_JSON:raise ValueError("Invalid private race state")
    data=json.loads(value)
    if not isinstance(data,dict) or set(data)!={"epoch","system","whatsapp","expires","revision","phase","selected","active","declined"} or not isinstance(data["declined"],list):
        raise ValueError("Invalid private race state")
    data["declined"]=tuple(data["declined"])
    return race.RaceState(**data)

def effect(state,op,endpoint):
    candidate=getattr(state,endpoint)
    return {"id":digest("mobile-effect:v1",state.epoch,state.revision,op,endpoint,candidate),
        "revision":state.revision,"op":op,"endpoint":endpoint,"candidate":candidate}

def expected_effects(state):
    if state.phase=="selected":
        loser=next(e for e in race.ENDPOINTS if e!=state.selected)
        return [effect(state,"isolate",loser),effect(state,"activate",state.selected)]
    if state.phase=="closing":return [effect(state,"close",e) for e in race.ENDPOINTS]
    return []

def pending(doc,state):
    if not isinstance(doc.effects_json,str) or len(doc.effects_json)>MAX_JSON:raise ValueError("Invalid mobile journal")
    rows=json.loads(doc.effects_json)
    expected=expected_effects(state)
    if not isinstance(rows,list) or len(rows)>2 or rows not in [expected,expected[1:]] or (expected and not rows):
        raise ValueError("Invalid mobile journal")
    return rows

def locked(parent,agent):
    if not ready() or not isinstance(parent,str) or not 0<len(parent)<=140 or not isinstance(agent,str) or not 0<len(agent)<=140:deny()
    reservations.lock_user(agent)
    # Same lock order for every operation, including close after parent ends.
    from onechat.calling.ledger import lock
    lock(parent)
    if not frappe.db.exists(DOCTYPE,parent):deny()
    doc=frappe.get_doc(DOCTYPE,parent,for_update=True)
    if doc.agent!=agent:deny()
    state=decode(doc.state_json)
    if state.revision!=doc.revision or state.phase!=doc.phase:raise ValueError("Race state mismatch")
    return doc,state,pending(doc,state)

def save(doc,state,rows):
    doc.update(dict(revision=state.revision,phase=state.phase,state_json=encode(state),
        effects_json=json.dumps(rows,separators=(",",":"))))
    doc.save(ignore_permissions=True)
    return state,rows

def policy_mode(value):
    from onechat.calling.mobile_endpoint_policy import resolve,Policy
    prefs=value[3]
    p=Policy(enabled=prefs["handoff_requested"],default=prefs["default_mode"],allow_override=prefs["allow_override"],
        allow_manual=prefs["allow_manual"],fallback_seconds=prefs["fallback_seconds"],allow_system_fallback=prefs["allow_system_fallback"])
    return resolve(p,value[0].call_preference or "inherit"),p

def schedule_for(doc,state):
    raw=doc.schedule_json
    if not isinstance(raw,str) or len(raw)>1024:raise ValueError("Invalid ring schedule")
    values=json.loads(raw)
    if not isinstance(values,dict) or set(values)!={"mode","opened","expires","mobile_due","system_fallback"}:raise ValueError("Invalid ring schedule")
    schedule=Schedule(**values)
    if schedule.expires!=state.expires:raise ValueError("Ring deadline mismatch")
    return schedule

def scope(parent,agent,account,endpoint_revision,policy_revision):
    """Revalidate exact direct offer, existing mobile consent and policy.

    No cached provider permission grants admission. A future adapter must
    independently prove fresh permission and a supported media bridge.
    """
    from onechat.calling import ledger,mobile_readiness
    from onechat.calling.agent import visible
    from onechat.calling.direct_agent import eligible
    call=ledger.lock(parent)
    if not call or call.account!=account or call.status!="Queued" or call.queue_user!=agent or call.agent or not call.prepared or not call.provider_accepted or not visible(call,agent) or not eligible(call,agent):
        deny()
    from frappe.utils import now_datetime,get_datetime
    now=now_datetime()
    if not call.answer_deadline or get_datetime(call.answer_deadline)<=now:deny()
    owner=reservations.active_owner(call,now)
    journal=frappe.db.get_value(DOCTYPE,parent,["lease_digest","schedule_json"],as_dict=True,for_update=True)
    if journal:
        if owner!=agent or not journal.lease_digest or not isinstance(call.reservation_digest,str) or not secrets.compare_digest(journal.lease_digest,call.reservation_digest):deny()
    elif owner:deny()
    if reservations.capacity_conflict(agent,parent,now,locking=True,mobile_parent=parent):deny()
    value,_=mobile_readiness.scope(agent,account,endpoint_revision)
    if not value or value[4]!=policy_revision or str(value[1].phone_id)!=str(call.phone_id):deny()
    mode,p=policy_mode(value)
    if mode not in ("parallel","system_first","whatsapp_only"):deny()
    if journal:
        try:
            saved=json.loads(journal.schedule_json)
            if saved.get("mode")!=mode:deny()
        except (ValueError,TypeError,AttributeError):deny()
    return call

def begin(parent,agent,account,endpoint_revision,policy_revision,*,provider_confirmed,bridge_qualified,context_approved):
    """Private future adapter contract. No live call sites in this release."""
    if not ready() or not isinstance(parent,str) or not 0<len(parent)<=140 or not isinstance(agent,str) or not 0<len(agent)<=140 or not all(v is True for v in (provider_confirmed,bridge_qualified,context_approved)):deny()
    if type(endpoint_revision) is not int or type(policy_revision) is not int:deny()
    reservations.lock_user(agent)
    call=scope(parent,agent,account,endpoint_revision,policy_revision)
    from frappe.utils import now_datetime,get_datetime
    if frappe.db.exists(DOCTYPE,parent):
        doc,state,rows=locked(parent,agent)
        if doc.account!=account or doc.phone_id!=str(call.phone_id) or doc.media_call_id!=call.call_id or doc.endpoint_revision!=endpoint_revision or doc.policy_revision!=policy_revision or state.phase in ("closing","closed") or (state.phase!="active" and int(time.time())>=state.expires):deny()
        return state,rows
    # User lock serializes races on different parent calls, too. Do not
    # allocate a second race while an earlier candidate has uncertain cleanup.
    if frappe.db.sql("select name from `tabOneChat Mobile Call Race` where agent=%s and phase!='closed' for update",(agent,)):
        deny()
    if frappe.db.table_exists("OneChat Mobile Provider Leg") and frappe.db.sql("select name from `tabOneChat Mobile Provider Leg` where agent=%s and status!='Closed' for update",(agent,)):
        deny()
    now=int(time.time())
    remaining=int((get_datetime(call.answer_deadline)-now_datetime()).total_seconds())
    remaining-=IVR_CLEANUP_SECONDS
    if remaining<5:deny()
    from onechat.calling.mobile_readiness import scope as endpoint_scope
    value,_=endpoint_scope(agent,account,endpoint_revision)
    if not value or value[4]!=policy_revision:deny()
    mode,p=policy_mode(value)
    lease=reservations.issue(call,agent,now_datetime())
    expires=now+min(remaining,lease["seconds"],race.MAX_SECONDS)
    try:
        plan=Schedule.plan(mode,now,expires,p.fallback_seconds,p.allow_system_fallback)
        state=race.RaceState.begin(secrets.token_hex(16),secrets.token_hex(16),secrets.token_hex(16),now,expires)
    except ValueError:deny()
    call.save(ignore_permissions=True)
    doc=frappe.get_doc(dict(doctype=DOCTYPE,parent_call=parent,agent=agent,account=account,
        endpoint_revision=endpoint_revision,policy_revision=policy_revision,phone_id=str(call.phone_id),media_call_id=call.call_id,lease_digest=call.reservation_digest,schedule_json=json.dumps(asdict(plan),separators=(",",":")),revision=0,phase=state.phase,
        state_json=encode(state),effects_json="[]"))
    doc.insert(ignore_permissions=True)
    return state,[]

def stage(parent,agent,epoch,revision,transition,endpoint=None,candidate=None,*,authenticated=False,media_ready=False,authorized=False):
    doc,state,rows=locked(parent,agent)
    if epoch!=state.epoch or type(revision) is not int or revision!=state.revision:return state,rows
    now=int(time.time())
    if transition=="close":next_state,ops=state.close()
    elif transition=="expire":next_state,ops=state.expire(now)
    elif transition in ("select","decline"):
        if rows:return state,rows
        next_state,ops=state.expire(now)
        if next_state==state:
            if transition=="select":
                if authorized is not True:return state,rows
                call=scope(parent,agent,doc.account,doc.endpoint_revision,doc.policy_revision)
                if str(call.phone_id)!=doc.phone_id or call.call_id!=doc.media_call_id:deny()
                next_state,ops=state.select(endpoint,candidate,now,authenticated=authenticated,media_ready=media_ready,authorized=authorized)
            else:next_state,ops=state.decline(endpoint,candidate,now,authenticated=authenticated)
    else:raise ValueError("Unknown race transition")
    if next_state==state:return state,rows
    return save(doc,next_state,[effect(next_state,op,e) for op,e in ops])

def acknowledge(parent,agent,epoch,revision,effect_id,*,confirmed,authorized=False):
    doc,state,rows=locked(parent,agent)
    if epoch!=state.epoch or type(revision) is not int or revision!=state.revision or confirmed is not True or not rows or rows[0]["id"]!=effect_id:
        return state,rows
    head=rows[0]
    now=int(time.time())
    if state.phase=="selected" and now>=state.expires:
        next_state,ops=state.close()
        return save(doc,next_state,[effect(next_state,op,e) for op,e in ops])
    if head["op"]=="activate":
        if authorized is not True:return state,rows
        call=scope(parent,agent,doc.account,doc.endpoint_revision,doc.policy_revision)
        if str(call.phone_id)!=doc.phone_id or call.call_id!=doc.media_call_id:deny()
        state=state.confirmed("activate",head["endpoint"],now,authorized=True)
        if state.phase!="active":return state,rows
    if head["op"]=="close" and len(rows)==1:
        state=state.confirmed("finish_close",head["endpoint"],now,authorized=False)
        from onechat.calling.ledger import lock
        parent_doc=lock(parent)
        if parent_doc and parent_doc.reservation_owner==agent and doc.lease_digest and parent_doc.reservation_digest==doc.lease_digest:
            reservations.clear(parent_doc)
            parent_doc.save(ignore_permissions=True)
    return save(doc,state,rows[1:])

def next_intent(parent,agent,epoch,revision,*,authorized=False):
    """Read only the head under lock. No network dispatch or durable claim.

    Future adapter must commit the revision fence before media I/O and
    implement effect-ID dedupe/confirmation in its own trusted executor.
    An expired selection is replaced with close intents, never activated.
    """
    doc,state,rows=locked(parent,agent)
    if epoch!=state.epoch or type(revision) is not int or revision!=state.revision:return state,None
    next_state,ops=state.expire(int(time.time()))
    if next_state!=state:
        state,rows=save(doc,next_state,[effect(next_state,op,e) for op,e in ops])
    if not rows:return state,None
    if rows[0]["op"]=="activate":
        if authorized is not True:return state,None
        call=scope(parent,agent,doc.account,doc.endpoint_revision,doc.policy_revision)
        if str(call.phone_id)!=doc.phone_id or call.call_id!=doc.media_call_id:deny()
    return state,rows[0]
