"""Private transactional persistence for the two-leg switch policy.

No whitelisted methods, dispatcher, scheduler or capacity override. A future
trusted media adapter must prove each effect before acknowledging it; unknown
outcomes remain pending and never grant permission to activate another leg.
"""
import hashlib
import json
import secrets
from dataclasses import asdict

import frappe
from frappe import _
from onechat.calling import reservations,internal_signal_policy as device
from onechat.calling.call_switch_policy import Leg,Workspace,Phase,SwitchError

DOCTYPE="OneChat Call Switch Workspace"
TRANSITIONS=frozenset(("begin","held","connected","abort","expire","restored","swap","swapped"))
EFFECTS=frozenset(("pause","connect_muted","activate","cancel_candidate","restore","hold"))
MAX_JSON=4096


def deny():
    frappe.throw(_("Call switch workspace is unavailable."),frappe.PermissionError)


def encode(state):
    return json.dumps(asdict(state),separators=(",",":"),sort_keys=True)


def decode(value):
    if not isinstance(value,str) or len(value)>MAX_JSON:raise SwitchError("Invalid workspace data")
    try:
        row=json.loads(value)
        if set(row)!={"foreground","background","phase","revision","operation","until","restore_pair"}:
            raise ValueError("shape")
        row["foreground"]=Leg(**row["foreground"])
        row["background"]=Leg(**row["background"]) if row["background"] is not None else None
        row["phase"]=Phase(row["phase"])
        return Workspace(**row)
    except (ValueError,TypeError,KeyError,RecursionError) as exc:
        raise SwitchError("Invalid workspace data") from exc


def effect_id(epoch,revision,index,op,leg):
    return hashlib.sha256(json.dumps([epoch,revision,index,op,leg.key,leg.transport],separators=(",",":")).encode()).hexdigest()


def effect_rows(epoch,revision,effects):
    return [{"id":effect_id(epoch,revision,i,op,leg),"index":i,"revision":revision,"op":op,"leg":asdict(leg)} for i,(op,leg) in enumerate(effects)]


def pending(doc,state):
    try:
        if not isinstance(doc.effects_json,str) or len(doc.effects_json)>MAX_JSON:raise ValueError("size")
        rows=json.loads(doc.effects_json)
        if not isinstance(rows,list) or len(rows)>2:raise ValueError("count")
        for row in rows:
            if not isinstance(row,dict) or set(row)!={"id","index","revision","op","leg"} or row["op"] not in EFFECTS or row["revision"]!=state.revision or type(row["index"]) is not int or row["index"] not in (0,1):
                raise ValueError("effect")
            leg=Leg(**row["leg"])
            if leg not in (state.foreground,state.background) or row["id"]!=effect_id(doc.epoch,state.revision,row["index"],row["op"],leg):
                raise ValueError("id")
        if len(rows)==2 and [r["index"] for r in rows]!=[0,1]:raise ValueError("order")
        return rows
    except (ValueError,TypeError,KeyError,RecursionError) as exc:
        raise SwitchError("Invalid pending effect data") from exc


def _locked(user,token):
    # Same user-row lock order as transport admission, then the private row.
    if not isinstance(user,str) or user!=frappe.session.user:deny()
    reservations.lock_user(user)
    if not frappe.db.exists(DOCTYPE,user):deny()
    doc=frappe.get_doc(DOCTYPE,user,for_update=True)
    if not device.matches(doc.device_digest,token):deny()
    state=decode(doc.state_json)
    if state.revision!=doc.revision:raise SwitchError("Workspace revision mismatch")
    return doc,state,pending(doc,state)


def open_internal(user,token,call_name):
    """Open only for the authenticated owner of an existing connected internal leg."""
    from onechat.calling import internal_signal as sig
    if user!=frappe.session.user or not sig.ready():deny()
    reservations.lock_user(user)
    doc,role=sig.locked(call_name,user)
    if doc.status!="Connected" or not device.matches(doc.get(role+"_claim"),token):deny()
    foreground=Leg(call_name,"Internal")
    if frappe.db.exists(DOCTYPE,user):
        _,state,rows=_locked(user,token)
        if state.foreground!=foreground or state.phase!=Phase.IDLE or rows:deny()
        return state
    state=Workspace(foreground)
    frappe.get_doc({"doctype":DOCTYPE,"user":user,"epoch":secrets.token_hex(16),
        "device_digest":device.claim_digest(token),"revision":0,"state_json":encode(state),"effects_json":"[]"}).insert(ignore_permissions=True)
    return state


def read(user,token):
    _,state,rows=_locked(user,token)
    return state,rows


def stage(user,token,expected_revision,transition,*args,**kwargs):
    """Trusted adapter only; never pass request-body authorization booleans here."""
    doc,state,rows=_locked(user,token)
    if transition not in TRANSITIONS:raise SwitchError("Unknown transition")
    if type(expected_revision) is not int or expected_revision!=state.revision or rows:
        return state,rows
    next_state,effects=getattr(state,transition)(*args,**kwargs)
    if next_state==state:return state,rows
    rows=effect_rows(doc.epoch,next_state.revision,effects)
    doc.revision=next_state.revision
    doc.state_json=encode(next_state)
    doc.effects_json=json.dumps(rows,separators=(",",":"))
    doc.save(ignore_permissions=True)
    return next_state,rows


def acknowledge(user,token,expected_revision,expected_id,*,confirmed):
    """Only a verified effect completion can advance the ordered journal."""
    doc,state,rows=_locked(user,token)
    if confirmed is not True or type(expected_revision) is not int or expected_revision!=state.revision or not rows or expected_id!=rows[0]["id"]:
        return state,rows
    rows=rows[1:]
    doc.effects_json=json.dumps(rows,separators=(",",":"))
    doc.save(ignore_permissions=True)
    return state,rows
