"""One bounded directed internal waiting offer over a sole browser external leg.
Caller and callee User locks serialize invitation and answer. The source
identity is durable; a replacement source or unverified hold cannot admit it.
"""
import frappe
from frappe.utils import now_datetime,add_to_date,get_datetime
from onechat.calling import internal_pair as pair,internal_sessions as calls,inbound_switch as inbound,reservations as r

GATE="onechat_internal_waiting_pilot"

def enabled():
    from onechat.calling.qualified_features import released
    return released(GATE) and pair.enabled() and frappe.db.has_column(calls.DOCTYPE,"waiting_source")

def source(user,exclude=None):
    from onechat.calling import ledger,mixed_switch as mixed,outbound_attempts as out
    if not enabled():return None
    if [n for n in pair.names(user) if n!=exclude]:return None
    incoming=[row[0] for row in inbound.active(user)]
    outgoing=mixed.outbound_names(user)
    if len(incoming)+len(outgoing)!=1:return None
    kind,name=("inbound",incoming[0]) if incoming else ("outbound",outgoing[0])
    if inbound.other_conflict(user,"",now_datetime(),exclude_outbound=name if outgoing else None,exclude_internal=exclude):return None
    doc=ledger.lock(name) if incoming else out.lock(name)
    if not doc or doc.agent!=user or doc.status not in ("Connected","Held") or not doc.provider_accepted or not pair.enabled(doc.account):return None
    if incoming:
        from onechat.calling.agent import visible
        if not doc.agent_device_digest or not doc.agent_seen_at or get_datetime(doc.agent_seen_at)<=add_to_date(now_datetime(),seconds=-45) or not visible(doc,user):return None
    else:
        if not doc.device_digest or not doc.answer_applied or doc.media_closed or out.expired(doc):return None
        try:out.check_scope(doc)
        except Exception:return None
    return kind,name,doc

def validate(doc,user,token,held_kind,held_name):
    """Under callee lock; do not accept a replacement source."""
    from onechat.calling import mixed_switch as mixed,outbound_attempts as out
    if not r.available_agent(user) or frappe.db.get_value("OneChat Extension",user,"internal_dnd",for_update=True):calls._deny()
    if not getattr(doc,"waiting_source",None):
        if held_kind is not None or held_name is not None:calls._deny()
        return
    if not enabled():calls._deny()
    if held_kind is None and held_name is None:
        # Original ended while ringing; ordinary idle answer is allowed,
        # but never claim over a new unrelated call or reservation.
        if inbound.active(user) or mixed.outbound_names(user) or inbound.other_conflict(user,"",now_datetime(),exclude_internal=doc.name):calls._deny()
        return
    if (held_kind,held_name)!=(doc.waiting_kind,doc.waiting_source):calls._deny()
    found=source(user,doc.name)
    if not found or found[:2]!=(held_kind,held_name):calls._deny()
    if held_kind=="inbound":inbound.verify_held(found[2],user,token,now_datetime(),admitting=False)
    else:mixed.verify_outbound(found[2],user,token)

