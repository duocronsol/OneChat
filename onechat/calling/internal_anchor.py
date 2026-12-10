"""Signed two-peer server anchor for internal voice.

Only existing authenticated participant endpoints invoke the sidecar.
Server media proof, not a browser's media=1 report, confirms connection
and hold. No SDP is persisted or exchanged between agents in this mode.
"""
import frappe
from onechat.calling import internal_sessions as calls
from onechat.calling.signaling import SignalError

ACCOUNT="onechat-internal"
GATE="onechat_internal_media_anchor_pilot"

def configured():
    from onechat.calling.qualified_features import released
    return released(GATE) and frappe.db.table_exists(calls.DOCTYPE) and frappe.db.has_column(calls.DOCTYPE,"anchored")

def available():
    if not configured():return False
    from onechat.calling.client import request_voice
    try:
        proof=request_voice(frappe.local.site,"configuration-test","internal-anchor-capabilities","capabilities")
        return proof.get("internal_anchor_pilot") is True
    except SignalError:return False

def anchored(doc):
    return bool(getattr(doc,"anchored",0))

def control(doc,op,sdp=None):
    if not anchored(doc) or not calls.KEY.fullmatch(doc.name) or op not in ("status","hold","resume","close","caller_offer","callee_offer"):
        raise SignalError("Internal media unavailable.")
    from onechat.calling.client import request_voice
    return request_voice(frappe.local.site,ACCOUNT,doc.name,"internal_"+op,sdp)

def connected(proof,*,held=None):
    return (isinstance(proof,dict) and proof.get("caller")=="connected" and proof.get("agent")=="connected"
        and proof.get("outbound") is False and type(proof.get("held")) is bool and (held is None or proof["held"] is held))

def confirm_hold(doc,desired):
    # Never publish a hold/resume on transport success alone.
    if type(desired) is not bool:raise SignalError("Invalid hold")
    before=control(doc,"status")
    if not connected(before):raise SignalError("Internal media not connected.")
    if before["held"] is not desired:
        if control(doc,"hold" if desired else "resume").get("ok") is not True:raise SignalError("Internal hold not confirmed.")
    if not connected(control(doc,"status"),held=desired):raise SignalError("Internal hold not confirmed.")

def cleanup(name):
    if not isinstance(name,str) or not calls.KEY.fullmatch(name) or not frappe.db.has_column(calls.DOCTYPE,"anchored"):return
    doc=frappe.get_doc(calls.DOCTYPE,name)
    from onechat.calling.session_state import FINAL
    if not anchored(doc) or doc.status not in FINAL:return
    try:control(doc,"close")
    except SignalError:pass # bounded sidecar expiry is the second boundary
