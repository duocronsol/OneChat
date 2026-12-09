"""Project confirmed mobile arbitration into the existing inbound call ledger."""
from dataclasses import replace
import frappe
from frappe.utils import now_datetime,cint,get_datetime
from onechat.calling import ledger,reservations,mobile_race_store as store

def publish(doc,state):
    """Called in the same transaction as confirmed activation."""
    if state.phase!="active" or state.active not in ("system","whatsapp"):store.deny()
    parent=store.scope(doc.name,doc.agent,doc.account,doc.endpoint_revision,doc.policy_revision)
    if parent.call_id!=doc.media_call_id or str(parent.phone_id)!=doc.phone_id:store.deny()
    if state.active=="system" and not doc.browser_digest:store.deny()
    now=now_datetime()
    parent.agent=doc.agent
    parent.status="Connected"
    parent.queue_since=None
    parent.accepted_at=parent.accepted_at or now
    parent.agent_seen_at=now
    parent.first_agent_at=parent.first_agent_at or now
    parent.last_handoff_at=now
    parent.handoff_count=cint(parent.handoff_count)+1
    parent.agent_device_digest=doc.browser_digest if state.active=="system" else None
    reservations.clear_waiting(parent)
    parent.save(ignore_permissions=True)
    user=frappe.db.get_value("OneChat User",{"user":doc.agent},"name")
    if user:frappe.db.set_value("OneChat User",user,"last_voice_assigned_at",now,update_modified=False)
    frappe.cache().delete_value("onechat:voice:answer:"+doc.name)
    return parent

def exact_parent(doc):
    parent=ledger.lock(doc.name)
    if parent and (parent.account!=doc.account or str(parent.phone_id)!=doc.phone_id or parent.call_id!=doc.media_call_id):
        store.deny()
    return parent

def retire_system(doc,state,*,confirmed):
    """Only the already confirmed and promoted browser becomes ordinary."""
    if confirmed is not True or state.phase!="active" or state.active!="system":store.deny()
    parent=exact_parent(doc)
    if not parent or parent.agent!=doc.agent or parent.status not in ("Connected","Held") or not doc.browser_digest or parent.agent_device_digest!=doc.browser_digest:store.deny()
    state=replace(state,phase="closed",selected="",active="",revision=state.revision+1)
    store.save(doc,state,[])
    from onechat.calling.flow_assignment import schedule
    schedule(parent)
    return state

def finish(doc):
    """Close an active parent, or restore a still-open ordinary offer.

    A timed-out offer may have caused the IVR worker to exit while private
    ownership was unresolved; do not resurrect it after the hard deadline.
    """
    parent=exact_parent(doc)
    if not parent or parent.status in ledger.FINAL:return
    if parent.status in ("Connected","Held") and parent.agent==doc.agent:
        parent.status="Completed"
    elif parent.status=="Queued" and parent.queue_user==doc.agent and not parent.agent:
        if parent.answer_deadline and get_datetime(parent.answer_deadline)>now_datetime():
            from onechat.calling.notify import incoming
            incoming(parent)
            return
        # The running IVR or invitation worker owns the no-answer edge.
        # It may still be waiting for the signed media release.
        if parent.queue_source in ("IVR","Invitation") and not parent.first_agent_at:
            return
        parent.status="Missed"
    else:return
    parent.ended_at=now_datetime()
    reservations.clear_waiting(parent)
    parent.save(ignore_permissions=True)
    frappe.enqueue("onechat.calling.ledger.terminate_media",name=parent.name,queue="short",enqueue_after_commit=True)
    from onechat.calling.conversation_episode import schedule
    schedule(parent,parent.name)
