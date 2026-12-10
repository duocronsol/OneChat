"""Opt-in two inbound WhatsApp calls, same authenticated browser and workline.

The normal capacity check remains unchanged for all other transports.
A second admission requires one exactly owned, freshly verified held leg.
All admission/resume mutations take the same User row lock, then call locks.
No client assertion of held/media readiness is authoritative.
"""
import hmac
import frappe
from frappe import _
from frappe.utils import now_datetime, get_datetime, add_to_date
from onechat.calling import internal_signal_policy as device
from onechat.calling import reservations as r

CALL="OneChat Voice Call"

def ready():
    return frappe.db.has_column(CALL,"agent_device_digest")

def enabled(account):
    from onechat.calling.settings import feature,account_enabled
    return bool(ready() and account_enabled(account) and feature(account,"voice_multi_call"))

def deny():
    frappe.throw(_("Call switching is unavailable on this device."),frappe.PermissionError)

def bind(doc,token):
    if token is None:return
    try:digest=device.claim_digest(token)
    except ValueError:deny()
    if ready():doc.agent_device_digest=digest

def check_token(doc,token):
    stored=getattr(doc,"agent_device_digest",None)
    if stored and not device.matches(stored,token):deny()

def active(user):
    return frappe.db.sql("select name from `tabOneChat Voice Call` where agent=%s and status in ('Connected','Held') order by name for update",(user,))

def other_conflict(user,exclude,now,exclude_outbound=None,exclude_internal=None,exclude_attended=None,exclude_outbound_attended=None,exclude_internal_secondary=None,exclude_internal_transfer=None,exclude_conference=None,exclude_conference_conversion=None):
    from onechat.calling.mobile_admission import busy
    if busy(user,locking=True):return True
    from onechat.calling.attended import busy as attended_busy
    if attended_busy(user,exclude_attended,locking=True):return True
    from onechat.calling.outbound_attended import busy as outbound_attended_busy
    if outbound_attended_busy(user,exclude_outbound_attended,locking=True):return True
    from onechat.calling.conference import busy as conference_busy
    if conference_busy(user,locking=True,exclude_room=exclude_conference):return True
    from onechat.calling.internal_transfer import busy as internal_transfer_busy
    if internal_transfer_busy(user,exclude_internal_transfer,locking=True):return True
    from onechat.calling.conference_conversion import busy as conversion_busy
    if conversion_busy(user,exclude_conference_conversion,locking=True):return True
    if frappe.db.sql("""select name from `tabOneChat Voice Call`
        where reservation_owner=%s and reservation_until>%s and status in ('Ringing','Queued')
        and (answer_deadline is null or answer_deadline>%s) and name!=%s for update""",(user,now,now,exclude)):
        return True
    if frappe.db.table_exists("OneChat Outbound Attempt"):
        from onechat.calling.outbound_attempts import LIVE_SQL
        query="select name from `tabOneChat Outbound Attempt` where agent=%s and status in "+LIVE_SQL
        args=(user,)
        if exclude_outbound is not None:query+=" and name!=%s";args+=(exclude_outbound,)
        if frappe.db.sql(query+" for update",args):return True
    if frappe.db.table_exists("OneChat Call Session"):
        for field in ("caller","callee"):
            query=f"select name from `tabOneChat Call Session` where {field}=%s and status in ('Ringing','Connecting','Connected')"
            args=(user,)
            if exclude_internal is not None:query+=" and name!=%s";args+=(exclude_internal,)
            if exclude_internal_secondary is not None:query+=" and name!=%s";args+=(exclude_internal_secondary,)
            if frappe.db.sql(query+" for update",args):return True
    return False

def media_held(doc):
    from onechat.calling.ledger import control
    try:
        state=control(doc,"status")
        return state.get("held") is True and state.get("caller")=="connected" and state.get("agent")=="connected" and state.get("outbound") is not True
    except Exception:return False

def verify_held_digest(doc,user,digest,now,*,admitting=True):
    from onechat.calling.agent import visible
    from onechat.calling.ledger import account_enabled
    stored=doc.get("agent_device_digest") if doc else None
    if not (doc and doc.agent==user and doc.status=="Held" and doc.provider_accepted
        and (not admitting or enabled(doc.account)) and account_enabled(doc.account) and visible(doc,user)
        and isinstance(stored,str) and isinstance(digest,str) and len(stored)==len(digest)==64
        and hmac.compare_digest(stored,digest)
        and doc.agent_seen_at and get_datetime(doc.agent_seen_at)>add_to_date(now,seconds=-45)
        and media_held(doc)):deny()

def verify_held(doc,user,token,now,*,admitting=True):
    try:digest=device.claim_digest(token)
    except ValueError:deny()
    verify_held_digest(doc,user,digest,now,admitting=admitting)

def second(user,name,held_name,token):
    """Called on reserve AND answer, under the shared agent lock."""
    from onechat.calling.ledger import lock
    if not isinstance(held_name,str) or not held_name or len(held_name)>140 or name==held_name:deny()
    r.lock_user(user)
    now=now_datetime()

    if [row[0] for row in active(user)]!=[held_name] or other_conflict(user,name,now):deny()
    original=lock(held_name)
    verify_held(original,user,token,now)
    return original

def candidate(original,doc,user):
    # Only direct personal offers on the same business phone. Never
    # steal an ordinary rotating team offer or dial the same contact twice.
    if not (doc and doc.queue_user==user and doc.account==original.account
        and doc.phone_id==original.phone_id and doc.contact and doc.contact!=original.contact
        and enabled(doc.account)):deny()

def resume(doc,user,token):
    """The User row is already locked by the caller. Never resume over
    another active conversation or outstanding answer reservation."""
    from onechat.calling.ledger import lock
    names=[row[0] for row in active(user) if row[0]!=doc.name]
    if len(names)>1:deny()
    if other_conflict(user,doc.name,now_datetime()):
        if names:deny()
        from onechat.calling import internal_pair
        if internal_pair.names(user):internal_pair.resume_inbound(doc,user,token)
        else:
            from onechat.calling.mixed_switch import resume_inbound
            resume_inbound(doc,user,token)
        return
    if names:
        other=lock(names[0])
        verify_held(other,user,token,now_datetime(),admitting=False)
        if other.account!=doc.account or other.phone_id!=doc.phone_id:deny()

def confirmed_hold(doc,op):
    from onechat.calling.ledger import control
    from onechat.calling.signaling import SignalError
    desired=op=="hold"
    try:
        if control(doc,op).get("ok") is not True:
            raise SignalError("Call hold update not confirmed.")
        state=control(doc,"status")
        if state.get("held") is not desired or state.get("outbound") is True:
            raise SignalError("Call hold update not confirmed.")
        if not desired and (state.get("caller")!="connected" or state.get("agent")!="connected"):
            raise SignalError("Call media is not connected.")
    except Exception:
        if not desired:
            # An uncertain resume must not admit another audible leg.
            try:control(doc,"hold")
            except Exception:pass
        raise SignalError("Call hold update not confirmed.") from None
