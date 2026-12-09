"""Same-workline mixed-direction pilot: one incoming and one outgoing leg, same browser.

All cross-leg decisions hold the same agent User lock. No provider writes are
performed here. An outbound answer, database flag or browser assertion alone
is never enough to admit or resume a second leg.
"""
import hmac
import frappe
from frappe.utils import now_datetime
from onechat.calling import inbound_switch as inbound, reservations as r
from onechat.calling import internal_signal_policy as device

def enabled(account):
    from onechat.calling import outbound_attempts as out
    from onechat.calling.settings import feature
    return bool(inbound.ready() and out.enabled(account) and feature(account,"voice_mixed_call"))

def outbound_names(user):
    from onechat.calling import outbound_attempts as out
    if not out.ready():return []
    return [row[0] for row in frappe.db.sql(
        "select name from `tabOneChat Outbound Attempt` where agent=%s and status in "+out.LIVE_SQL+" order by name for update",(user,))]

def verify_outbound(doc,user,token,now=None,*,admitting=False):
    from onechat.calling import outbound_attempts as out
    if not (doc and doc.agent==user and doc.status=="Held" and doc.provider_accepted
        and doc.answer_applied and not doc.media_closed and not out.expired(doc)
        and device.matches(doc.device_digest,token)):inbound.deny()
    if admitting and not enabled(doc.account):inbound.deny()
    try:
        out.check_scope(doc)
        state=out.media(doc,"status")
        if (state.get("outbound") is True and state.get("outbound_answered") is True
            and state.get("held") is True and state.get("caller")=="connected" and state.get("agent")=="connected"):
            return
    except Exception:pass
    inbound.deny()

def second(user,name,held_name,token):
    from onechat.calling import outbound_attempts as out
    if not isinstance(held_name,str) or not out.KEY.fullmatch(held_name):inbound.deny()
    r.lock_user(user)
    if inbound.active(user) or outbound_names(user)!=[held_name]:inbound.deny()
    if inbound.other_conflict(user,name,now_datetime(),exclude_outbound=held_name):inbound.deny()
    original=out.lock(held_name)
    verify_outbound(original,user,token,admitting=True)
    return original

def candidate(original,doc,user):
    if not (doc and doc.queue_user==user and doc.account==original.account and
        doc.phone_id==original.phone_id and doc.contact and doc.contact!=original.contact
        and enabled(doc.account)):inbound.deny()

def resume_inbound(doc,user,token):
    """Only an established, exact-device held outbound leg is exempted."""
    from onechat.calling import outbound_attempts as out
    names=outbound_names(user)
    if len(names)!=1 or inbound.other_conflict(user,doc.name,now_datetime(),exclude_outbound=names[0]):inbound.deny()
    other=out.lock(names[0])
    verify_outbound(other,user,token)
    if other.account!=doc.account or other.phone_id!=doc.phone_id or other.contact==doc.contact:inbound.deny()

def resume_outbound(doc,user,token):
    """Do not unhold over another live leg or in-flight answer."""
    from onechat.calling.ledger import lock
    from onechat.calling import internal_pair
    if internal_pair.names(user):return internal_pair.resume_outbound(doc,user,token)
    names=outbound_names(user)
    if names!=[doc.name] or inbound.other_conflict(user,"",now_datetime(),exclude_outbound=doc.name):inbound.deny()
    incoming=[row[0] for row in inbound.active(user)]
    if not incoming:return
    if len(incoming)!=1:inbound.deny()
    other=lock(incoming[0])
    inbound.verify_held(other,user,token,now_datetime(),admitting=False)
    if other.account!=doc.account or other.phone_id!=doc.phone_id or other.contact==doc.contact:inbound.deny()

def reverse_ready():
    from onechat.calling import outbound_attempts as out
    return out.ready() and frappe.db.has_column(out.DOCTYPE,"held_inbound")

def verify_reverse(user,source,account,phone,contact,digest,attempt=None,*,admitting=True,allow_ended=False):
    """Caller owns User row lock; all phases revalidate the immutable source.

    Before a provider send, the source must be live and held. After a send,
    an ended source is safe only if no replacement incoming leg exists.
    Never store or reconstruct the browser's raw token for a worker.
    """
    from onechat.calling.ledger import lock
    if not reverse_ready() or not isinstance(source,str) or not 0<len(source)<=140:inbound.deny()
    if admitting and not enabled(account):inbound.deny()
    incoming=[row[0] for row in inbound.active(user)]
    if incoming!=[source] and not (allow_ended and not incoming):inbound.deny()
    if outbound_names(user)!=([attempt] if attempt else []):inbound.deny()
    if inbound.other_conflict(user,"",now_datetime(),exclude_outbound=attempt):inbound.deny()
    original=lock(source)
    if not original or original.account!=account or original.phone_id!=phone or original.contact==contact:inbound.deny()
    if not incoming:
        if (allow_ended and original.status in ("Completed","Failed","Missed","Rejected") and original.agent==user
            and isinstance(original.get("agent_device_digest"),str) and isinstance(digest,str)
            and len(digest)==64 and hmac.compare_digest(original.agent_device_digest,digest)):
            return original
        inbound.deny()
    inbound.verify_held_digest(original,user,digest,now_datetime(),admitting=False)
    return original

def recheck_reverse(doc,*,admitting=True,allow_ended=False):
    internal=getattr(doc,"held_internal",None)
    if internal:
        from onechat.calling.internal_pair import outbound_admission
        return outbound_admission(doc.agent,internal,doc.account,doc.device_digest,doc.name,admitting=admitting,allow_ended=allow_ended)
    source=getattr(doc,"held_inbound",None)
    if source:
        return verify_reverse(doc.agent,source,doc.account,doc.phone_id,doc.contact,doc.device_digest,
            doc.name,admitting=admitting,allow_ended=allow_ended)
