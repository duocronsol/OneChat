"""Normalize direct Meta business-initiated call callbacks after signature verification.

Status and SDP callbacks use different documented shapes. Never infer a
provider call from a phone number alone. The private attempt store validates
the account, receiving business phone, exact destination and provider ID.
"""
from dataclasses import dataclass,field
import re
from onechat.calling.signaling import checked_id,SignalError,MAX_BODY

KEY=re.compile(r"[a-f0-9]{32}\Z")
NUMBER=re.compile(r"[0-9]{7,15}\Z")

@dataclass(frozen=True)
class Event:
    call_id:str
    kind:str
    destination:str=""
    correlation:str=field(default="",repr=False)
    sdp:str=field(default="",repr=False)

def bounded_rows(value):
    return value[:100] if isinstance(value,list) else []

def parse(value):
    if not isinstance(value,dict):return []
    rows=[]
    for row in bounded_rows(value.get("calls")):
        if not isinstance(row,dict) or row.get("direction")!="BUSINESS_INITIATED":continue
        try:
            call_id=checked_id(row.get("id"))
            number=row.get("to") or ""
            if number and (not isinstance(number,str) or not NUMBER.fullmatch(number)):continue
            scoped=row.get("to_user_id")
            if number and isinstance(scoped,str) and NUMBER.fullmatch(scoped) and scoped!=number:continue
            correlation=row.get("biz_opaque_callback_data")
            correlation=correlation if isinstance(correlation,str) and KEY.fullmatch(correlation) else ""
            if row.get("event")=="connect":
                session=row.get("session") or {}
                sdp=session.get("sdp")
                if session.get("sdp_type")!="answer" or not isinstance(sdp,str) or not sdp.startswith("v=0") or len(sdp.encode())>MAX_BODY or "\x00" in sdp:continue
                rows.append(Event(call_id,"answer",number,correlation,sdp))
            elif row.get("event")=="terminate":
                status=str(row.get("status") or "").upper()
                rows.append(Event(call_id,"failed" if status=="FAILED" else "ended",number,correlation))
            elif row.get("event") in ("reject","failed","missed"):
                rows.append(Event(call_id,"rejected" if row["event"]=="reject" else "failed",number,correlation))
        except (SignalError,TypeError,ValueError,AttributeError):continue
    for row in bounded_rows(value.get("statuses")):
        if not isinstance(row,dict) or row.get("type")!="call":continue
        status=row.get("status")
        if not isinstance(status,str):continue
        kind={"RINGING":"ringing","ACCEPTED":"accepted","REJECTED":"rejected"}.get(status)
        if not kind:continue
        number=row.get("recipient_id") or ""
        if number and (not isinstance(number,str) or not NUMBER.fullmatch(number)):continue
        scoped=row.get("recipient_user_id")
        if number and isinstance(scoped,str) and NUMBER.fullmatch(scoped) and scoped!=number:continue
        correlation=row.get("biz_opaque_callback_data")
        correlation=correlation if isinstance(correlation,str) and KEY.fullmatch(correlation) else ""
        try:rows.append(Event(checked_id(row.get("id")),kind,number,correlation))
        except SignalError:continue
    return rows[:100]
