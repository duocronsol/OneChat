"""Exact-device two-call admission: anchored internal + one other browser leg.

All admissions and resumes hold the authenticated agent's User row before
locking call rows. No P2P internal hold, browser assertion or cached
capability grants a second call. Readiness-gated and never a third leg.
"""
import hmac
from datetime import timedelta
import frappe
from frappe.utils import now_datetime,get_datetime
from onechat.calling import internal_anchor as anchor,internal_sessions as calls,internal_signal_policy as device,inbound_switch as inbound,reservations as r
from onechat.calling.signaling import SignalError

GATE="onechat_internal_external_switch_pilot"

def enabled(account=None):
    from onechat.calling.qualified_features import released
    if not released(GATE) or not anchor.configured():return False
    if account is not None:
        from onechat.calling.ledger import account_enabled
        return account_enabled(account)
    return True

def names(user,locking=True):
    if not frappe.db.table_exists(calls.DOCTYPE):return []
    return [row[0] for row in frappe.db.sql("select name from `tabOneChat Call Session` where (caller=%s or callee=%s) and status in ('Ringing','Connecting','Connected') order by name"+(" for update" if locking else ""),(user,user))]

def advisory(user,account):
    if not enabled(account):return False
    return bool(frappe.db.exists(calls.DOCTYPE,{"caller":user,"status":"Connected","anchored":1}) or frappe.db.exists(calls.DOCTYPE,{"callee":user,"status":"Connected","anchored":1}))

def verify_internal_digest(name,user,claim,*,admitting=True,allow_ended=False):
    from onechat.calling import internal_signal as signal,session_state
    if admitting and not enabled():inbound.deny()
    if not isinstance(name,str) or not calls.KEY.fullmatch(name):inbound.deny()
    doc,role=signal.locked(name,user)
    stored=doc.get(role+"_claim")
    if not anchor.anchored(doc) or not isinstance(stored,str) or not isinstance(claim,str) or len(stored)!=64 or len(claim)!=64 or not hmac.compare_digest(stored,claim):inbound.deny()
    if allow_ended and doc.status in session_state.FINAL:return doc
    if doc.status!="Connected" or not doc.get(role+"_held") or not doc.caller_seen or not doc.callee_seen or min(get_datetime(doc.caller_seen),get_datetime(doc.callee_seen))<=now_datetime()-timedelta(seconds=45):inbound.deny()
    try:
        if anchor.connected(anchor.control(doc,"status"),held=True):return doc
    except SignalError:pass
    inbound.deny()

def verify_internal(doc,user,token,*,admitting=True):
    try:claim=device.claim_digest(token)
    except ValueError:inbound.deny()
    return verify_internal_digest(doc.name,user,claim,admitting=admitting)

def internal_source(user,name,token,exclude=None,*,admitting=True):
    """Exactly one other internal leg, confirmed held by the same device."""
    from onechat.calling.mixed_switch import outbound_names
    if admitting and not enabled():inbound.deny()
    if not isinstance(name,str) or not calls.KEY.fullmatch(name) or name==exclude:inbound.deny()
    if [n for n in names(user) if n!=exclude]!=[name] or inbound.active(user) or outbound_names(user) or inbound.other_conflict(user,"",now_datetime(),exclude_internal=name,exclude_internal_secondary=exclude):inbound.deny()
    try:claim=device.claim_digest(token)
    except ValueError:inbound.deny()
    return verify_internal_digest(name,user,claim,admitting=admitting)

def external_source(user,kind,name,token):
    """Internal start admission against exactly one held external leg."""
    from onechat.calling import mixed_switch as mixed,outbound_attempts as out,ledger
    if kind=="internal":return internal_source(user,name,token)
    if kind not in ("inbound","outbound") or not isinstance(name,str) or not name or len(name)>140 or not enabled():inbound.deny()
    incoming=[row[0] for row in inbound.active(user)]
    outgoing=mixed.outbound_names(user)
    if names(user):inbound.deny()
    if kind=="inbound":
        if incoming!=[name] or outgoing or inbound.other_conflict(user,"",now_datetime()):inbound.deny()
        doc=ledger.lock(name)
        if not doc or not enabled(doc.account):inbound.deny()
        inbound.verify_held(doc,user,token,now_datetime(),admitting=False)
    else:
        if incoming or outgoing!=[name] or inbound.other_conflict(user,"",now_datetime(),exclude_outbound=name):inbound.deny()
        doc=out.lock(name)
        if not doc or not enabled(doc.account):inbound.deny()
        mixed.verify_outbound(doc,user,token)
    return doc

def second(user,name,held_name,token):
    """Inbound reservation and answer, while a sole anchored internal call is held."""
    from onechat.calling.mixed_switch import outbound_names
    r.lock_user(user)
    if names(user)!=[held_name] or inbound.active(user) or outbound_names(user) or inbound.other_conflict(user,name,now_datetime(),exclude_internal=held_name):inbound.deny()
    try:claim=device.claim_digest(token)
    except ValueError:inbound.deny()
    return verify_internal_digest(held_name,user,claim)

def candidate(original,doc,user):
    if not doc or doc.queue_user!=user or not doc.contact or not enabled(doc.account):inbound.deny()

def outbound_admission(user,held_name,account,claim,attempt=None,*,admitting=True,allow_ended=False):
    from onechat.calling.mixed_switch import outbound_names
    if admitting and not enabled(account):inbound.deny()
    internal=names(user)
    if internal!=[held_name] and not (allow_ended and not internal):inbound.deny()
    if inbound.active(user) or outbound_names(user)!=([attempt] if attempt else []) or inbound.other_conflict(user,"",now_datetime(),exclude_outbound=attempt,exclude_internal=held_name):inbound.deny()
    return verify_internal_digest(held_name,user,claim,admitting=admitting,allow_ended=allow_ended and not internal)

def resume_inbound(doc,user,token):
    from onechat.calling.mixed_switch import outbound_names
    internal=names(user)
    if len(internal)!=1 or [row[0] for row in inbound.active(user)]!=[doc.name] or outbound_names(user) or inbound.other_conflict(user,doc.name,now_datetime(),exclude_internal=internal[0]):inbound.deny()
    try:claim=device.claim_digest(token)
    except ValueError:inbound.deny()
    verify_internal_digest(internal[0],user,claim,admitting=False)

def resume_outbound(doc,user,token):
    internal=names(user)
    if len(internal)!=1:inbound.deny()
    try:claim=device.claim_digest(token)
    except ValueError:inbound.deny()
    outbound_admission(user,internal[0],doc.account,claim,doc.name,admitting=False)

def resume_internal(doc,user,token):
    """Resume only when no external leg exists, or exact sibling is held."""
    from onechat.calling import mixed_switch as mixed,outbound_attempts as out,ledger
    internal=names(user)
    if len(internal)==2 and doc.name in internal:
        return internal_source(user,next(n for n in internal if n!=doc.name),token,doc.name,admitting=False)
    if internal!=[doc.name]:inbound.deny()
    incoming=[row[0] for row in inbound.active(user)]
    outgoing=mixed.outbound_names(user)
    if len(incoming)+len(outgoing)>1 or inbound.other_conflict(user,"",now_datetime(),exclude_outbound=outgoing[0] if outgoing else None,exclude_internal=doc.name):inbound.deny()
    if incoming:inbound.verify_held(ledger.lock(incoming[0]),user,token,now_datetime(),admitting=False)
    if outgoing:mixed.verify_outbound(out.lock(outgoing[0]),user,token)
