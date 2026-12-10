"""Explicitly consented promotion of a live internal call into a conference.

The two existing browsers keep their claimed WebRTC peers. A new private
group is created only after the other participant agrees to the exact roster.
Signed held conversion is published durably before either participant
can resume or a third agent can discover the conference.
"""
import json,secrets
from datetime import timedelta
import frappe
from frappe.utils import now_datetime,get_datetime,add_to_date
from onechat.calling import conference as conf,conference_media as media,internal_sessions as calls,internal_signal as sig,internal_anchor as anchor,internal_pair as pair,internal_signal_policy as device,internal_transfer as transfer,inbound_switch as inbound,reservations as r,session_state as state
from onechat.calling.signaling import SignalError
from onechat.collaboration import threads

DOCTYPE="OneChat Conference Conversion"
LIVE=("Offered","Commit","Adopt","Closing")
FENCED=("Commit","Adopt","Closing")

def schema():
    return conf.schema() and frappe.db.table_exists(DOCTYPE) and frappe.db.has_column(calls.DOCTYPE,"conference_intent")

def enabled():
    return schema() and anchor.configured()

def available():
    from onechat.calling.client import request_voice
    try:return request_voice(frappe.local.site,"configuration-test","conference-conversion-capabilities","capabilities").get("conference_convert") is True
    except SignalError:return False

def validate_fields(op,fields):
    if op not in ("conference_convert","conference_convert_status","conference_convert_abort") or not isinstance(fields,dict) or set(fields)!={"source","candidate","system"}:
        raise SignalError("Invalid conference conversion scope.")
    if not isinstance(fields["source"],str) or not calls.KEY.fullmatch(fields["source"]) or not all(isinstance(fields[k],str) and media.CANDIDATE.fullmatch(fields[k]) for k in ("candidate","system")) or fields["candidate"]==fields["system"]:
        raise SignalError("Invalid conference conversion scope.")
    return dict(fields)

def control(op,suffix):
    from onechat.calling.client import request_voice
    if not calls.KEY.fullmatch(op.name) or op.name==op.parent_session:raise SignalError("Invalid conversion scope.")
    return request_voice(frappe.local.site,media.ACCOUNT,op.name,"conference_convert"+suffix,
        conversion={"source":op.parent_session,"candidate":op.caller_candidate,"system":op.callee_candidate})

def proof(op,st):
    if not isinstance(st,dict) or (st.get("room"),st.get("source"),st.get("caller_candidate"),st.get("callee_candidate"))!=(op.name,op.parent_session,op.caller_candidate,op.callee_candidate) or any(type(st.get(k)) is not bool for k in ("committed","present","aborted")) or (st["present"] and not st["committed"]) or (st["committed"] and st["aborted"]):
        raise SignalError("Invalid conference conversion proof.")
    return st

def busy(user,exclude=None,locking=False):
    if not schema():return False
    q="select name from `tabOneChat Conference Conversion` where status in ('Commit','Adopt','Closing') and (host=%s or peer=%s)"
    args=(user,user)
    if exclude:q+=" and name!=%s";args+=(exclude,)
    if locking:q+=" for update"
    return bool(frappe.db.sql(q,args))

def intent(doc):
    key=getattr(doc,"conference_intent",None)
    if not schema() or not isinstance(key,str) or not calls.KEY.fullmatch(key):return None
    return frappe.get_doc(DOCTYPE,key) if frappe.db.exists(DOCTYPE,key) else None

def guard(doc):
    op=intent(doc)
    if op and op.status in FENCED:calls._deny()

def room_ready(name):
    if not schema():return True
    status=frappe.db.get_value(DOCTYPE,name,"status")
    return not status or status=="Completed"

def save(op,status=None):
    if status:op.status=status
    op.save(ignore_permissions=True)

def wake(name):
    frappe.enqueue("onechat.calling.conference_conversion.recover",name=name,queue="short",timeout=60,
        job_id="onechat-conference-conversion-"+name,deduplicate=True,enqueue_after_commit=True)

def notice(op):
    for user in (op.host,op.peer):
        if calls._registered(user):
            try:frappe.publish_realtime("onechat_internal_call",{},user=user,after_commit=True)
            except Exception:pass

def targets(op):
    try:values=json.loads(op.invited_json)
    except (ValueError,TypeError):calls._deny()
    if not isinstance(values,list) or not 1<=len(values)<=2 or not all(isinstance(u,str) and 0<len(u)<=140 for u in values) or len(set(values))!=len(values) or set(values)&{op.host,op.peer}:calls._deny()
    return values

def expired(op):
    return not op.deadline or get_datetime(op.deadline)<=now_datetime()

def lock(name,user=None):
    if not schema() or not isinstance(name,str) or not calls.KEY.fullmatch(name):calls._deny()
    row=frappe.db.get_value(DOCTYPE,name,["host","peer","parent_session"],as_dict=True)
    if not row or user and user not in (row.host,row.peer):calls._deny()
    for u in sorted((row.host,row.peer)):r.lock_user(u)
    if not frappe.db.get_value(DOCTYPE,name,"name",for_update=True):calls._deny()
    op=frappe.get_doc(DOCTYPE,name,for_update=True)
    if (op.host,op.peer,op.parent_session)!=(row.host,row.peer,row.parent_session):calls._deny()
    doc=calls._lock(op.parent_session)
    if not doc:calls._deny()
    return op,doc

def check_claim(op,doc,user,token):
    role=calls._role(doc,user)
    if user not in (op.host,op.peer) or doc.name!=op.parent_session or not device.matches(op.get(role+"_claim"),token) or doc.get(role+"_claim")!=op.get(role+"_claim"):calls._deny()
    return role

def validate(op,doc,*,signed=True,check_targets=False):
    if not enabled() or expired(op) or op.host==op.peer:calls._deny()
    doc,role=sig.locked(doc.name,op.host)
    other=transfer.other(role)
    old=transfer.intent(doc)
    if old and old.status in transfer.LIVE:calls._deny()
    if not (doc.status=="Connected" and anchor.anchored(doc) and doc.get(other)==op.peer
        and doc.caller_claim==op.caller_claim and doc.callee_claim==op.callee_claim
        and doc.get(role+"_held") and not doc.get(other+"_held") and transfer.fresh(doc)):calls._deny()
    for user in (op.host,op.peer):
        if pair.names(user)!=[doc.name] or inbound.active(user) or inbound.other_conflict(user,"",now_datetime(),
            exclude_internal=doc.name,exclude_conference=op.name,exclude_conference_conversion=op.name):calls._deny()
    if check_targets:
        if not all(conf.available_user(u) and calls._registered(u) and not r.capacity_conflict(u,"",now_datetime(),locking=False) for u in targets(op)):calls._deny()
    if signed and not anchor.connected(anchor.control(doc,"status"),held=True):calls._deny()
    return doc

@frappe.whitelist(methods=["POST"])
def start(parent,participants,token):
    user=sig.actor()
    if not enabled() or not available() or not isinstance(parent,str) or not calls.KEY.fullmatch(parent):calls._deny()
    selected=conf.invite_list(participants)
    if not 1<=len(selected)<=2:calls._deny()
    row=frappe.db.get_value(calls.DOCTYPE,parent,["caller","callee"],as_dict=True)
    if not row or user not in (row.caller,row.callee):calls._deny()
    peer=row.callee if row.caller==user else row.caller
    if set(selected)&{user,peer}:calls._deny()
    for u in sorted((user,peer)):r.lock_user(u)
    doc,role=sig.locked(parent,user)
    sig.claim(doc,role,token,touch=False)
    old=intent(doc)
    if old and old.status in LIVE:
        if old.host==user and old.get(role+"_claim")==device.claim_digest(token) and targets(old)==selected:return {"name":old.name,"status":old.status}
        calls._deny()
    if not doc.caller_claim or not doc.callee_claim:calls._deny()
    key=secrets.token_hex(32)
    op=frappe.get_doc({"doctype":DOCTYPE,"record_key":key,"parent_session":doc.name,"host":user,"peer":peer,
        "caller_claim":doc.caller_claim,"callee_claim":doc.callee_claim,"invited_json":json.dumps(selected,separators=(",",":")),
        "status":"Offered","deadline":add_to_date(now_datetime(),seconds=75)})
    op.name=key
    validate(op,doc,check_targets=True)
    op.insert(ignore_permissions=True)
    doc.conference_intent=key;doc.save(ignore_permissions=True)
    notice(op)
    return {"name":key,"status":op.status}

def create_room(op,doc):
    invitees=targets(op)
    name=threads.create_group(op.host,[op.peer,*invitees],"Conference call","Group",op.name[:32])
    thread,ident,host_member=threads.access(name,op.host,lock=True)
    expected={op.host,op.peer,*invitees}
    if {m["user"] for m in threads.describe(thread,ident)["members"]}!=expected:calls._deny()
    room=frappe.get_doc({"doctype":conf.ROOM,"record_key":op.name,"thread":name,"host":op.host,"status":"Open",
        "activity_seq":int(thread.activity_seq or 0)+1,
        "ends_at":min(add_to_date(now_datetime(),seconds=conf.ROOM_SECONDS),get_datetime(doc.connected_at)+timedelta(seconds=conf.ROOM_SECONDS))}).insert(ignore_permissions=True)
    rows=[]
    for u in (doc.caller,doc.callee):
        m=threads.membership(name,threads.identity(u),True)
        p=conf.new_part(room,u,m,"Connecting")
        role=calls._role(doc,u)
        p.claim_digest=op.get(role+"_claim");p.save(ignore_permissions=True)
        op.set(role+"_candidate",p.candidate)
        rows.append(p)
    rows.extend(conf.new_part(room,u,threads.membership(name,threads.identity(u),True),"Invited") for u in invitees)
    if conf.project(room,thread)!=room.activity_seq:calls._deny()
    return room,thread,rows

@frappe.whitelist(methods=["POST"])
def accept(name,parent,token):
    user=sig.actor();op,doc=lock(name,user);check_claim(op,doc,user,token)
    if user!=op.peer or parent!=doc.name:calls._deny()
    if op.status!="Offered":return {"status":op.status}
    if expired(op):save(op,"Cancelled");notice(op);return {"status":op.status}
    doc=validate(op,doc,check_targets=True)
    create_room(op,doc)
    save(op,"Commit");notice(op);wake(op.name)
    return {"status":op.status}

@frappe.whitelist(methods=["POST"])
def cancel(name,parent,token):
    user=sig.actor();op,doc=lock(name,user);check_claim(op,doc,user,token)
    if parent!=doc.name:calls._deny()
    if op.status=="Offered":save(op,"Cancelled");notice(op)
    elif op.status in FENCED:wake(op.name)
    return {"status":op.status}

def projection(doc,user):
    op=intent(doc)
    if not op or op.status not in LIVE or user not in (op.host,op.peer):return {}
    names=[frappe.db.get_value("OneChat User",{"user":u},"full_name") or u for u in targets(op)]
    return {"conference_conversion":{"name":op.name,"role":"host" if user==op.host else "peer","status":op.status,"invitees":names,
        "remaining_seconds":max(0,int((get_datetime(op.deadline)-now_datetime()).total_seconds())) if op.deadline else 0}}

def handoff(doc,user,role,token):
    op=intent(doc)
    if not op or op.status not in (*FENCED,"Completed"):return None
    check_claim(op,doc,user,token)
    if op.status=="Completed":
        room=conf.lock_room(op.name);row=conf.lock_part(room,user);thread=threads.lock_thread(room.thread)
        conf.check_claim(row,token)
        if room.status!="Open" or row.status!="Connected" or conf.due(row):return None
        result=sig.projection(doc,user)
        result.update(status="Connected",anchor_confirmed=False,conference_adopt=conf.projection(room,thread,row),conference_from=doc.name)
        return result
    if doc.status in state.ACTIVE and sig.claim(doc,role,token):doc.save(ignore_permissions=True)
    result=sig.projection(doc,user)
    result.update(status="Connected",anchor_confirmed=False)
    wake(op.name)
    return result

def participants(op,room,thread,rows):
    result=[]
    for u in (op.host,op.peer):
        row=next((p for p in rows if p.user==u),None)
        if not row or row.status not in ("Connecting","Connected") or not conf.member(room,thread,u,row) or conf.due(row):calls._deny()
        result.append(row)
    # Exact original role/candidate binding. A changed room cannot be reused.
    parent=frappe.db.get_value(calls.DOCTYPE,op.parent_session,["caller","callee"],as_dict=True)
    if not parent:calls._deny()
    for p in result:
        role="caller" if p.user==parent.caller else "callee" if p.user==parent.callee else None
        if not role or p.candidate!=op.get(role+"_candidate") or p.claim_digest!=op.get(role+"_claim"):calls._deny()
    return result

def finish_parent(doc,op):
    if doc.status=="Connected":
        calls._apply(doc,"hangup",calls._role(doc,op.host));sig.notice(doc)

def close_conversion(op,doc,room,thread,rows,committed):
    save(op,"Closing")
    if committed:finish_parent(doc,op)
    conf.close_room(room,thread,rows)
    if room.status=="Completed":
        save(op,"Cancelled");notice(op)

def recover(name):
    if not schema():return
    op,doc=lock(name)
    if op.status not in LIVE:return
    if op.status=="Offered":
        if expired(op) or doc.status in state.FINAL or not enabled():save(op,"Cancelled");notice(op)
        return
    room=conf.lock_room(name);thread=threads.lock_thread(room.thread);rows=conf.parts(room)
    try:st=proof(op,control(op,"_status"))
    except SignalError:return
    if op.status=="Closing":
        if not st["committed"] and not st["aborted"]:
            try:st=proof(op,control(op,"_abort"))
            except SignalError:return
        close_conversion(op,doc,room,thread,rows,st["committed"]);return
    if op.status=="Commit":
        valid=False
        if not expired(op) and room.status=="Open":
            try:
                doc=validate(op,doc,signed=not st["committed"])
                seats=participants(op,room,thread,rows);valid=True
            except (SignalError,frappe.PermissionError):pass
        if not valid:
            try:st=proof(op,control(op,"_abort"))
            except SignalError:return
            if st["committed"] or st["aborted"]:close_conversion(op,doc,room,thread,rows,st["committed"])
            return
        if not st["committed"]:
            try:st=proof(op,control(op,""))
            except SignalError:return
        if not st["committed"]:
            if st["aborted"]:close_conversion(op,doc,room,thread,rows,False)
            return
        if not st["present"]:close_conversion(op,doc,room,thread,rows,True);return
        try:
            validate(op,doc,signed=False)
            for p in seats:
                status=conf.signed_status(room,p)
                if status.get("held") is not True or status.get("revision")!=1 or status.get("action")!="hold":raise SignalError("Invalid retained seat.")
                conf.sync_connected(p,status)
        except (SignalError,frappe.PermissionError):
            close_conversion(op,doc,room,thread,rows,True);return
        finish_parent(doc,op)
        save(op,"Adopt");conf.project(room,thread);notice(op)
        return
    if op.status=="Adopt":
        if expired(op) or not enabled() or room.status!="Open" or not st["present"] or not st["committed"]:
            close_conversion(op,doc,room,thread,rows,True);return
        try:
            seats=participants(op,room,thread,rows)
            # Retained peers are already consented. Preserve explicit mute
            # locally; resume only the exact held seats at revision two.
            for p in seats:
                status=conf.signed_status(room,p)
                if status.get("revision")==1 and status.get("held") is True:
                    media.control(room.name,"command",p.candidate,revision=2,action="resume")
                    status=conf.signed_status(room,p)
                if status.get("revision")!=2 or status.get("action")!="resume" or status.get("held") is not False:raise SignalError("Resume not confirmed.")
                conf.sync_connected(p,status)
        except frappe.PermissionError:
            close_conversion(op,doc,room,thread,rows,True);return
        except SignalError:return
        for p in rows:
            if p.status=="Invited":p.deadline=add_to_date(now_datetime(),seconds=conf.INVITE_SECONDS);p.save(ignore_permissions=True)
        save(op,"Completed");notice(op);conf.notify(room,rows);conf.project(room,thread)

def sweep():
    if not schema():return
    for name in frappe.get_all(DOCTYPE,filters={"status":["in",list(LIVE)]},pluck="name",order_by="modified asc",limit_page_length=40):wake(name)
