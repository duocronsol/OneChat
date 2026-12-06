"""Provider contract for future business-initiated WhatsApp calls.

No network calls or public write methods. Require fresh permission evidence
from the exact business phone and destination before dispatch; the future
adapter must separately enforce agent capacity and durable idempotency.
"""
import re
from onechat.calling.signaling import SignalError,checked_id,MAX_BODY

PHONE=re.compile(r"[0-9]{7,15}\Z")
CORRELATION=re.compile(r"[a-f0-9]{32}\Z")

def destination(value):
    if not isinstance(value,str) or not PHONE.fullmatch(value):
        raise SignalError("A matched full WhatsApp number is required.")
    return value

def permission(value,now):
    """Return minimal conservative status; no provider identifiers or raw errors."""
    unavailable={"status":"unavailable","can_call":False,"can_request":False}
    if not isinstance(value,dict) or value.get("messaging_product")!="whatsapp" or type(now) is not int:
        return unavailable
    p=value.get("permission")
    actions=value.get("actions")
    if not isinstance(p,dict) or not isinstance(actions,list) or len(actions)>16:
        return unavailable
    status=p.get("status")
    if status not in ("temporary","permanent","no_permission"):
        return unavailable
    expiry=p.get("expiration_time",p.get("expiration"))
    if "expiration_time" in p and "expiration" in p and p["expiration_time"]!=p["expiration"]:
        return unavailable
    if expiry is not None and (type(expiry) is not int or expiry<0):
        return unavailable
    if status=="temporary" and (type(expiry) is not int or expiry<=now):
        status="no_permission"
    if status=="permanent" and expiry is not None:
        return unavailable
    def allowed(name):
        rows=[row for row in actions if isinstance(row,dict) and row.get("action_name")==name]
        if len(rows)!=1 or rows[0].get("can_perform_action") is not True:return False
        limits=rows[0].get("limits",[])
        if not isinstance(limits,list) or len(limits)>16:return False
        for limit in limits:
            if not isinstance(limit,dict):return False
            used,cap=limit.get("current_usage"),limit.get("max_allowed")
            if type(used) is not int or type(cap) is not int or used<0 or cap<1 or used>=cap:return False
        return True
    return {"status":status,"can_call":status in ("temporary","permanent") and allowed("start_call"),"can_request":allowed("send_call_permission_request")}

def connect_payload(number,offer,correlation):
    destination(number)
    if not isinstance(correlation,str) or not CORRELATION.fullmatch(correlation):
        raise SignalError("Invalid outbound attempt correlation.")
    if not isinstance(offer,str) or len(offer.encode())>MAX_BODY or not offer.startswith("v=0") or "\x00" in offer:
        raise SignalError("Invalid media offer.")
    media=[line for line in offer.splitlines() if line.startswith("m=")]
    if len(media)!=1 or not media[0].startswith("m=audio ") or "UDP/TLS/RTP/SAVPF" not in media[0]:
        raise SignalError("Only secure audio calls are supported.")
    return {"messaging_product":"whatsapp","to":number,"action":"connect",
        "session":{"sdp_type":"offer","sdp":offer},"biz_opaque_callback_data":correlation}

def response_id(value):
    if not isinstance(value,dict) or value.get("messaging_product")!="whatsapp":
        raise SignalError("Meta did not confirm the outbound attempt.")
    calls=value.get("calls")
    if not isinstance(calls,list) or len(calls)!=1 or not isinstance(calls[0],dict):
        raise SignalError("Meta did not confirm the outbound attempt.")
    return checked_id(calls[0].get("id"))
