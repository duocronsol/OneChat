"""Default-off, dedicated-worker orchestration of direct customer offers.

The account context gate and the sidecar pilot must be independently enabled.
Do not put long polling or provider I/O on the IVR or short ERP workers.
Every step owns one transaction; commit the next effect before executing it.
"""
import time
import re
import frappe
from frappe.utils import now_datetime
from onechat.calling import mobile_provider as provider,mobile_race_store as store,mobile_executor as executor,mobile_media as media,mobile_parent as parent,mobile_browser as browser,ledger,reservations
from onechat.calling.signaling import SignalError

QUEUE="onechat_voice_mobile"
DISPATCH_QUEUE="onechat_voice_mobile_dispatch"
LIMIT=64

def configured():
    return frappe.conf.get("onechat_mobile_runtime_pilot") is True and frappe.conf.get("onechat_mobile_dedicated_workers") is True

def enabled(account=None):
    return configured() and provider.enabled(account)

def queue_ready():
    try:
        from frappe.utils.background_jobs import get_queue,get_workers
        return all(get_workers(queue=get_queue(name)) for name in (QUEUE,DISPATCH_QUEUE))
    except Exception:return False

def enqueue(name):
    """Only a parent record key crosses the queue. No number or SDP."""
    return frappe.enqueue("onechat.calling.mobile_runtime.run",name=name,queue=QUEUE,
        timeout=150,job_id="onechat-mobile-"+name,deduplicate=True,enqueue_after_commit=True)

def offered(doc):
    if not configured() or doc.status!="Queued" or not doc.queue_user or not doc.prepared or not doc.provider_accepted:return
    if not enabled(doc.account) or not queue_ready():return
    from onechat.calling.mobile_route_policy import fallback_granted
    if not fallback_granted(doc):enqueue(doc.name)

def start(name):
    """Worker-only admission. Fresh permission before taking the lease."""
    if not enabled():return False
    if not frappe.db.exists(ledger.CALL,name):return False
    row=frappe.get_doc(ledger.CALL,name)
    if row.status!="Queued" or not row.queue_user or not row.prepared or not row.provider_accepted or not enabled(row.account):return False
    from onechat.calling import mobile_readiness as readiness,mobile_route_policy as routing
    decision=routing.strict(row)
    if routing.fallback_granted(row,decision):return False
    def unavailable():
        routing.grant_fallback(name,row.queue_user,decision)
        return False
    if not executor.available():return unavailable()
    value,_=readiness.scope(row.queue_user,row.account)
    if not value:return unavailable()
    mode,_=store.policy_mode(value)
    if mode not in ("parallel","system_first") and not (mode=="whatsapp_only" and decision):return False
    if readiness.provider_check(value[1],value[2]).get("can_call") is not True:return unavailable()
    revision,policy_revision=int(value[0].revision),value[4]
    # End preflight read snapshot before taking the current locking reads.
    frappe.db.rollback()
    try:
        if mode=="whatsapp_only" and not routing.enabled(row.account):return False
        state,_=store.begin(name,row.queue_user,row.account,revision,policy_revision,
            provider_confirmed=True,bridge_qualified=True,context_approved=True)
        provider.reserve(name,row.queue_user,state.epoch)
    except (frappe.PermissionError,ValueError,SignalError):
        frappe.db.rollback()
        return unavailable()
    frappe.publish_realtime("onechat_voice_incoming",{},user=row.queue_user,after_commit=True)
    frappe.db.commit()
    return True

def close(doc,state):
    store.stage(doc.name,doc.agent,state.epoch,state.revision,"close")
    return "closing"

def active_mobile(doc,state,current):
    from onechat.calling import mobile_readiness as readiness
    from onechat.calling.agent import visible
    if not enabled(doc.account) or not current or current.status!="Connected" or current.agent!=doc.agent or not visible(current,doc.agent):return close(doc,state)
    loaded=provider.lock(state.whatsapp)
    if not loaded or loaded[0].status!="Connecting" or not loaded[0].accepted or not loaded[0].answer_applied:return close(doc,state)
    value,_=readiness.scope(doc.agent,doc.account,doc.endpoint_revision)
    if not value or value[4]!=doc.policy_revision or str(value[1].phone_id)!=doc.phone_id:return close(doc,state)
    if provider.destination_digest(doc.account,doc.phone_id,value[2])!=loaded[0].destination_digest or str(value[1].business_id)!=loaded[0].business_id:return close(doc,state)
    try:st=media.status(frappe.local.site,doc.phone_id,doc.name,state.epoch)
    except SignalError:return "active_unconfirmed"
    if not (st.get("epoch")==state.epoch and st.get("revision")==state.revision and st.get("active")=="whatsapp" and st.get("closing") is False and st.get("caller")=="connected" and st.get("whatsapp")=="connected" and st.get("system")=="absent"):
        return close(doc,state)
    current.agent_seen_at=now_datetime()
    current.save(ignore_permissions=True)
    return "active"

def step(name):
    """A single bounded, lock-serialized action, no sleep or commit."""
    agent=frappe.db.get_value(store.DOCTYPE,name,"agent")
    if not agent:return "missing"
    doc,state,rows=store.locked(name,agent)
    current=parent.exact_parent(doc)
    if getattr(doc,"move_json",None):
        from onechat.calling.mobile_move import step as move_step
        return move_step(doc,state,current)
    if getattr(doc,"return_json",None):
        from onechat.calling.mobile_return import step as return_step
        return return_step(doc,state,current)
    if state.phase=="closed":
        leg=provider.lock(state.whatsapp)
        if leg and leg[0].status!="Closed":
            result=provider.reconcile(state.whatsapp)
            if result!="Closed":
                updated=provider.lock(state.whatsapp)
                if updated:provider.deadline(updated[0],60);provider.save(updated[0])
            return "closed" if result=="Closed" else "unresolved"
        return "closed"
    if state.phase=="closing":
        # Promotion can succeed immediately before a transaction rollback
        # or cancellation. The old mobile tombstone must not detach a
        # newer ordinary agent. Close only the same still-owned parent.
        if current and current.status in ("Connected","Held") and current.agent==agent and doc.browser_digest and current.agent_device_digest==doc.browser_digest:
            try:
                proof=media.status(frappe.local.site,doc.phone_id,name,state.epoch)
                if proof.get("epoch")==state.epoch and proof.get("promoted") is True:
                    ledger.control(current,"close")
            except SignalError:pass
        result=executor.execute_head(name,agent,state.epoch,state.revision,cleanup_only=True,publish_parent=True)
        return "released" if result.get("phase")=="closed" else "closing"
    if not current or current.status in ledger.FINAL:
        return close(doc,state)
    if state.phase=="active":
        if state.active=="system":
            # A confirmed system winner becomes an ordinary browser call.
            if current.status not in ("Connected","Held") or current.agent!=agent:return close(doc,state)
            if media.promote_system(frappe.local.site,doc.phone_id,name,state):
                parent.retire_system(doc,state,confirmed=True)
                frappe.publish_realtime("onechat_voice_incoming",{},user=agent,after_commit=True)
                return "retired"
            return "promoting"
        return active_mobile(doc,state,current)
    if not enabled(doc.account) or current.status!="Queued" or int(time.time())>=state.expires:
        return close(doc,state)
    if state.phase=="selected":
        result=provider.execute_journal(name,agent,state.epoch,state.revision,publish_parent=True)
        return "projected" if result.get("phase")=="active" else result.get("phase") or "selected"
    try:store.scope(name,agent,doc.account,doc.endpoint_revision,doc.policy_revision)
    except (frappe.PermissionError,ValueError):return close(doc,state)
    # A ready browser wins before any still-undispatched delayed candidate.
    if browser.select_ready(doc,state):return "selected"
    loaded=provider.lock(state.whatsapp)
    if not loaded:return close(doc,state)
    leg,_,_=loaded
    if leg.status=="Reserved":
        if store.schedule_for(doc,state).mobile_allowed(state,int(time.time())):
            enqueue_dispatch(leg.name)
            return "offering"
    elif leg.status=="Connecting":
        if provider.select_ready(leg.name):return "selected"
    return "offering"

def enqueue_dispatch(candidate):
    # Independent dedicated worker prevents a slow permission/ICE call
    # from monopolizing the short arbitration loop.
    return frappe.enqueue("onechat.calling.mobile_runtime.dispatch_job",candidate=candidate,
        queue=DISPATCH_QUEUE,timeout=150,job_id="onechat-mobile-dispatch-"+candidate,
        deduplicate=True,enqueue_after_commit=True)

def dispatch_job(candidate):
    from onechat.calling.mobile_race import key
    if not key(candidate) or not enabled():return
    try:
        provider.dispatch(candidate)
        parent_name=frappe.db.get_value(provider.DOCTYPE,candidate,"parent_call")
        if parent_name:wake(parent_name)
        frappe.db.commit()
    except Exception:
        frappe.db.rollback()

def run(name):
    """Dedicated worker. Release locks after every durable transition."""
    if not isinstance(name,str) or not re.fullmatch(r"[a-f0-9]{64}",name) or not store.ready() or not provider.ready():return
    if not frappe.db.exists(store.DOCTYPE,name):
        if not start(name):return
    until=time.monotonic()+60
    while time.monotonic()<until:
        try:
            result=step(name)
            frappe.db.commit()
        except Exception:
            frappe.db.rollback()
            # Unknown effects remain journaled for reconciliation. Never
            # retry a provider connect from an ambiguous dispatch claim.
            return
        if result in ("active","active_unconfirmed","closed","unresolved","missing"):return
        time.sleep(.5)

def sweep():
    """Bounded recovery, no provider I/O in scheduler. Existing unfinished
    races remain recoverable after the admission gate is disabled."""
    if frappe.conf.get("onechat_mobile_dedicated_workers") is not True or not provider.ready() or not queue_ready():return
    names=frappe.get_all(store.DOCTYPE,filters={"phase":["!=","closed"]},pluck="name",order_by="modified asc",limit_page_length=LIMIT)
    due=frappe.get_all(provider.DOCTYPE,filters={"status":["!=","Closed"],"deadline":["<=",now_datetime()]},pluck="parent_call",order_by="deadline asc",limit_page_length=LIMIT)
    for name in dict.fromkeys([*names,*due]):
        enqueue(name)

def wake(name):
    try:
        if frappe.conf.get("onechat_mobile_dedicated_workers") is True and queue_ready():
            enqueue(name)
    except Exception:
        # A committed journal remains recoverable by the bounded sweep.
        pass
