"""Private signed media adapter for the dormant mobile race journal.

Never calls Meta, never accepts a handset number, and has no public RPC or
live caller. A production executor must integrate the parent answer lease,
permission rechecks, locking and reconciliation before enabling the pilot.
"""
import re
from onechat.calling.signaling import SignalError
from onechat.calling import mobile_race as race
from onechat.collaboration.keys import digest

FIELDS={
    "mobile_bind":{"epoch","system","whatsapp","expires"},
    "mobile_browser_offer":{"epoch","endpoint","candidate","revision"},
    "mobile_offer":{"epoch","endpoint","candidate","revision"},
    "mobile_answer":{"epoch","endpoint","candidate","revision"},
    "mobile_status":{"epoch"},
    "mobile_effect":{"epoch","endpoint","candidate","revision","action","effect"},
}
EFFECT_ID=re.compile(r"[a-f0-9]{64}\Z")

def validate_fields(op,value):
    if op not in FIELDS or not isinstance(value,dict) or set(value)!=FIELDS[op]:
        raise SignalError("Invalid private mobile media fields.")
    for field in ("epoch","system","whatsapp","candidate"):
        if field in value and not race.key(value[field]):raise SignalError("Invalid mobile candidate.")
    if "revision" in value and (type(value["revision"]) is not int or not 0<=value["revision"]<=2147483646):
        raise SignalError("Invalid media revision.")
    if "expires" in value and (type(value["expires"]) is not int or value["expires"]<=0):
        raise SignalError("Invalid mobile deadline.")
    if "endpoint" in value and value["endpoint"] not in race.ENDPOINTS:
        raise SignalError("Invalid mobile endpoint.")
    if "effect" in value:
        if value["action"] not in ("isolate","activate","close") or not isinstance(value["effect"],str) or not EFFECT_ID.fullmatch(value["effect"]):
            raise SignalError("Invalid mobile effect.")
        expected=digest("mobile-effect:v1",value["epoch"],value["revision"],value["action"],value["endpoint"],value["candidate"])
        if value["effect"]!=expected or value["revision"]<1:raise SignalError("Invalid mobile effect.")
    if op in ("mobile_offer","mobile_answer","mobile_browser_offer"):
        expected="system" if op=="mobile_browser_offer" else "whatsapp"
        if value["endpoint"]!=expected or value["revision"]!=0:raise SignalError("Invalid mobile negotiation.")
    if op=="mobile_bind" and len({value["epoch"],value["system"],value["whatsapp"]})!=3:
        raise SignalError("Invalid mobile race identity.")
    return dict(value)

def call(site,phone,parent,op,fields,sdp=None):
    from onechat.calling.client import request_voice
    return request_voice(site,phone,parent,op,sdp,mobile=validate_fields(op,fields))

def bind(site,phone,parent,state):
    if state.phase!="offering" or state.revision!=0:raise SignalError("Mobile race is not open.")
    return call(site,phone,parent,"mobile_bind",dict(epoch=state.epoch,system=state.system,whatsapp=state.whatsapp,expires=state.expires))

def candidate_fields(state,endpoint):
    if endpoint not in race.ENDPOINTS or state.phase!="offering" or state.revision!=0:raise SignalError("Mobile candidate is not open.")
    return dict(epoch=state.epoch,endpoint=endpoint,candidate=getattr(state,endpoint),revision=0)

def negotiate(site,phone,parent,state,endpoint,sdp=None):
    fields=candidate_fields(state,endpoint)
    if endpoint=="system":
        if not isinstance(sdp,str) or not sdp.startswith("v=0"):raise SignalError("Invalid system offer.")
        return call(site,phone,parent,"mobile_browser_offer",fields,sdp)
    if sdp is not None and (not isinstance(sdp,str) or not sdp.startswith("v=0")):raise SignalError("Invalid mobile answer.")
    return call(site,phone,parent,"mobile_answer" if sdp is not None else "mobile_offer",fields,sdp)

def status(site,phone,parent,epoch):
    return call(site,phone,parent,"mobile_status",{"epoch":epoch})

def fields_for(state,head):
    if not isinstance(head,dict) or set(head)!={"id","revision","op","endpoint","candidate"}:raise SignalError("Invalid journal head.")
    endpoint=head["endpoint"]
    if endpoint not in race.ENDPOINTS or getattr(state,endpoint)!=head["candidate"] or state.revision!=head["revision"]:
        raise SignalError("Journal identity mismatch.")
    if (state.phase=="selected" and head["op"]=="isolate" and endpoint!=state.selected) or (state.phase=="selected" and head["op"]=="activate" and endpoint==state.selected) or (state.phase=="closing" and head["op"]=="close"):
        return validate_fields("mobile_effect",dict(epoch=state.epoch,revision=state.revision,action=head["op"],endpoint=endpoint,candidate=head["candidate"],effect=head["id"]))
    raise SignalError("Invalid journal phase.")

def confirmed(state,head,result):
    if not isinstance(result,dict):return False
    fields=fields_for(state,head)
    if result.get("epoch")!=state.epoch or type(result.get("revision")) is not int or result["revision"]!=state.revision or result.get("last_effect")!=fields["effect"]:
        return False
    endpoint=fields["endpoint"];other=next(e for e in race.ENDPOINTS if e!=endpoint)
    if fields["action"]=="isolate":
        return result.get("closing") is False and result.get("isolated")==endpoint and result.get(endpoint)=="absent" and result.get("active")==""
    if fields["action"]=="activate":
        answered="system_answered" if endpoint=="system" else "answered"
        return result.get("closing") is False and result.get("active")==endpoint and result.get("isolated")==other and result.get(other)=="absent" and result.get("caller")=="connected" and result.get(endpoint)=="connected" and result.get(answered) is True
    return result.get("closing") is True and result.get("active")=="" and result.get(endpoint)=="absent"

def execute_effect(site,phone,parent,state,head,*,activation_authorized=False):
    """One idempotent media intent. Return proof only from the status read.

    Caller must own journal head and revalidate activation authorization
    under the same parent lock. No transaction commit or acknowledgement
    occurs here. Unknown network outcomes stay unconfirmed.
    """
    fields=fields_for(state,head)
    if fields["action"]=="activate" and activation_authorized is not True:return False
    try:
        current=status(site,phone,parent,state.epoch)
        if confirmed(state,head,current):return True
        if current.get("epoch")!=state.epoch or type(current.get("revision")) is not int or current["revision"]>state.revision:return False
        if current.get("closing") is True and fields["action"]!="close":return False
        if fields["action"]=="activate" and (current["revision"]!=state.revision or current.get("isolated") not in race.ENDPOINTS or current.get("isolated")==fields["endpoint"] or current.get("active")!=""):return False
        call(site,phone,parent,"mobile_effect",fields)
        return confirmed(state,head,status(site,phone,parent,state.epoch))
    except SignalError:return False
