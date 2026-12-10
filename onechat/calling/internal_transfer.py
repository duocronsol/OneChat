"""Internal attended transfer between two held, server-anchored calls.

All three users retain their existing exact browser claims. The receiving
parties explicitly accept before a private signed splice retires both
source legs. A new DM/session records only the new participants; no old
conversation membership is changed. Commit and resume are separate
durable phases so a timeout cannot grant a second active audio path.
"""
import secrets
from datetime import timedelta
import frappe
from frappe.utils import now_datetime,get_datetime,add_to_date
from onechat.calling import internal_sessions as calls,internal_signal as sig,internal_anchor as anchor,internal_pair as pair,internal_signal_policy as device,inbound_switch as inbound,reservations as r,session_state as state
from onechat.calling.signaling import SignalError

DOCTYPE="OneChat Internal Transfer"
LIVE=("Offered","Commit","Adopt","Closing")
FENCED=("Commit","Adopt","Closing")
ROLES=("caller-caller","caller-callee","callee-caller","callee-callee")
SECONDS=90

def schema():
    return frappe.db.table_exists(DOCTYPE) and frappe.db.has_column(calls.DOCTYPE,"transfer_intent")

def enabled():
    return bool(schema() and pair.enabled())

def available():
    from onechat.calling.client import request_voice
    try:return request_voice(frappe.local.site,"configuration-test","internal-splice-capability","capabilities").get("internal_splice") is True
    except SignalError:return False

def busy(user,exclude=None,locking=False):
    if not schema():return False
    q="select name from `tabOneChat Internal Transfer` where status in ('Commit','Adopt','Closing') and (source=%s or remote=%s or target=%s)"
    args=(user,user,user)
    if exclude:q+=" and name!=%s";args+=(exclude,)
    if locking:q+=" for update"
    return bool(frappe.db.sql(q,args))

def validate_fields(op,fields):
    if op not in ("internal_splice","internal_splice_status","internal_splice_abort") or not isinstance(fields,dict) or set(fields)!={"source","candidate","endpoint"}:
        raise SignalError("Invalid internal transfer scope.")
    if not all(isinstance(fields[k],str) and calls.KEY.fullmatch(fields[k]) for k in ("source","candidate")) or fields["source"]==fields["candidate"] or fields["endpoint"] not in ROLES:
        raise SignalError("Invalid internal transfer scope.")
    return dict(fields)

def control(op,action):
    from onechat.calling.client import request_voice
    if not calls.KEY.fullmatch(op.original) or op.original in (op.consult,op.name):raise SignalError("Invalid internal transfer scope.")
    return request_voice(frappe.local.site,anchor.ACCOUNT,op.original,"internal_splice"+action,
        splice={"source":op.consult,"candidate":op.name,"endpoint":op.roles})

def proof(op,result):
    if not isinstance(result,dict) or (result.get("original"),result.get("consult"),result.get("successor"),result.get("roles"))!=(op.original,op.consult,op.name,op.roles) or type(result.get("committed")) is not bool or type(result.get("present")) is not bool:
        raise SignalError("Invalid internal transfer proof.")
    if result["present"] and not result["committed"]:raise SignalError("Invalid internal transfer proof.")
    return result

def connected(st,held):
    return st.get("committed") is True and st.get("present") is True and st.get("held") is held and st.get("caller_connected") is True and st.get("agent_connected") is True

def other(role):
    return "callee" if role=="caller" else "caller"

def expired(op):
    return not op.deadline or get_datetime(op.deadline)<=now_datetime()

def save(op,status=None):
    if status:op.status=status
    op.save(ignore_permissions=True)

def notify(op):
    for user in (op.source,op.remote,op.target):
        if calls._registered(user):
            try:frappe.publish_realtime("onechat_internal_call",{},user=user,after_commit=True)
            except Exception:pass

def wake(name):
    frappe.enqueue("onechat.calling.internal_transfer.recover",name=name,queue="short",timeout=60,
        job_id="onechat-internal-transfer-"+name,deduplicate=True,enqueue_after_commit=True)

def lock_intent(name,user=None):
    if not schema() or not isinstance(name,str) or not calls.KEY.fullmatch(name):calls._deny()
    row=frappe.db.get_value(DOCTYPE,name,["source","remote","target","original","consult"],as_dict=True)
    if not row or user and user not in (row.source,row.remote,row.target):calls._deny()
    for u in sorted((row.source,row.remote,row.target)):r.lock_user(u)
    if not frappe.db.get_value(DOCTYPE,name,"name",for_update=True):calls._deny()
    op=frappe.get_doc(DOCTYPE,name,for_update=True)
    if (op.source,op.remote,op.target,op.original,op.consult)!=(row.source,row.remote,row.target,row.original,row.consult):calls._deny()
    # Stable call ordering before either conversation is locked.
    legs={key:calls._lock(key) for key in sorted((op.original,op.consult))}
    if not all(legs.values()):calls._deny()
    return op,legs[op.original],legs[op.consult]

def intent(doc):
    name=getattr(doc,"transfer_intent",None)
    if not isinstance(name,str) or not calls.KEY.fullmatch(name) or not schema():return None
    if not frappe.db.exists(DOCTYPE,name):return None
    return frappe.get_doc(DOCTYPE,name)

def guard(doc):
    op=intent(doc)
    if op and op.status in FENCED:calls._deny()

def fresh(doc):
    return bool(doc.caller_seen and doc.callee_seen and min(get_datetime(doc.caller_seen),get_datetime(doc.callee_seen))>now_datetime()-timedelta(seconds=45))

def validate(op,a,b,*,held,media=True,admitting=True):
    if admitting and not enabled():calls._deny()
    if len({op.source,op.remote,op.target})!=3 or op.roles not in ROLES or a.name==b.name:calls._deny()
    ar,br=op.roles.split("-")
    # Authorize all participants against their original membership epochs.
    a,role_a=sig.locked(a.name,op.source)
    b,role_b=sig.locked(b.name,op.source)
    if (role_a,role_b)!=(ar,br):calls._deny()
    from onechat.calling.conference_conversion import intent as conversion_intent,LIVE as conversion_live
    for leg in (a,b):
        op2=conversion_intent(leg)
        if op2 and op2.status in conversion_live:calls._deny()
    if not all(calls._registered(u) for u in (op.source,op.remote,op.target)):calls._deny()
    if not (a.status==b.status=="Connected" and anchor.anchored(a) and anchor.anchored(b)
        and a.get(other(ar))==op.remote and b.get(other(br))==op.target
        and a.get(ar+"_claim")==b.get(br+"_claim")==op.source_claim
        and a.get(other(ar)+"_claim")==op.remote_claim and b.get(other(br)+"_claim")==op.target_claim
        and a.get(ar+"_held") and not a.get(other(ar)+"_held")
        and not b.get(br+"_held") and bool(b.get(other(br)+"_held")) is held
        and fresh(a) and fresh(b)):calls._deny()
    for u,expected in ((op.source,{a.name,b.name}),(op.remote,{a.name}),(op.target,{b.name})):
        # The successor is a reserved Connecting row only after consent.
        names=set(pair.names(u))
        if u!=op.source and op.status in FENCED and frappe.db.exists(calls.DOCTYPE,op.name):expected.add(op.name)
        if names!=expected or inbound.active(u):calls._deny()
        ordered=sorted(expected)
        if inbound.other_conflict(u,"",now_datetime(),exclude_internal=ordered[0],
                exclude_internal_secondary=ordered[1] if len(ordered)>1 else None,exclude_internal_transfer=op.name):calls._deny()
    if media and (not anchor.connected(anchor.control(a,"status"),held=True)
            or not anchor.connected(anchor.control(b,"status"),held=held)):calls._deny()
    return a,b

def claim(op,user,leg,token):
    if user==op.source and leg in (op.original,op.consult):stored=op.source_claim
    elif user==op.remote and leg==op.original:stored=op.remote_claim
    elif user==op.target and leg==op.consult:stored=op.target_claim
    else:calls._deny()
    if not device.matches(stored,token):calls._deny()

@frappe.whitelist(methods=["POST"])
def start(original,consultation,token):
    user=sig.actor()
    if not enabled() or not available() or not all(isinstance(k,str) and calls.KEY.fullmatch(k) for k in (original,consultation)) or original==consultation:calls._deny()
    rows=[frappe.db.get_value(calls.DOCTYPE,k,["caller","callee"],as_dict=True) for k in (original,consultation)]
    if not all(row and user in (row.caller,row.callee) for row in rows):calls._deny()
    remote,target=[row.callee if row.caller==user else row.caller for row in rows]
    if len({user,remote,target})!=3:calls._deny()
    for u in sorted((user,remote,target)):r.lock_user(u)
    legs={key:calls._lock(key) for key in sorted((original,consultation))}
    a,b=legs[original],legs[consultation]
    if not a or not b:calls._deny()
    ar,br=calls._role(a,user),calls._role(b,user)
    sig.claim(a,ar,token,touch=False);sig.claim(b,br,token,touch=False)
    old=intent(a)
    if old and old.status in LIVE:
        if old.source==user and old.consult==consultation and old.source_claim==device.claim_digest(token):return {"name":old.name,"status":old.status}
        calls._deny()
    if intent(b) and intent(b).status in LIVE:calls._deny()
    if not a.get(other(ar)+"_claim") or not b.get(other(br)+"_claim"):calls._deny()
    op=frappe.get_doc({"doctype":DOCTYPE,"record_key":secrets.token_hex(32),"original":a.name,"consult":b.name,
        "source":user,"remote":remote,"target":target,"roles":ar+"-"+br,"source_claim":device.claim_digest(token),
        "remote_claim":a.get(other(ar)+"_claim"),"target_claim":b.get(other(br)+"_claim"),
        "status":"Offered","deadline":add_to_date(now_datetime(),seconds=SECONDS)})
    # The random record key is also the exact signed successor media key.
    op.name=op.record_key
    a,b=validate(op,a,b,held=False)
    op.insert(ignore_permissions=True)
    for leg in (a,b):
        leg.transfer_intent=op.name;leg.save(ignore_permissions=True)
    notify(op)
    return {"name":op.name,"status":op.status}

def successor(op,a,b):
    from onechat.collaboration import threads,activity
    from onechat.calling import extensions
    thread=threads.get_or_create_dm(op.remote,op.target)
    ar,br=op.roles.split("-")
    numbers=[frappe.db.get_value(extensions.DOCTYPE,u,"extension",for_update=True) for u in (op.remote,op.target)]
    if not all(numbers):calls._deny()
    moment=now_datetime()
    doc=frappe.get_doc({"doctype":calls.DOCTYPE,"session_key":op.name,"thread":thread,"transport":"Internal",
        "caller":op.remote,"callee":op.target,"caller_extension":numbers[0],"callee_extension":numbers[1],
        "status":"Connecting","anchored":1,"caller_claim":op.remote_claim,"callee_claim":op.target_claim,
        "caller_seen":moment,"callee_seen":moment,"accepted_at":moment,"deadline":op.deadline,
        "caller_held":1,"callee_held":1,"transfer_intent":op.name}).insert(ignore_permissions=True)
    activity.project_call(doc)
    return doc

@frappe.whitelist(methods=["POST"])
def accept(name,leg,token):
    user=sig.actor();op,a,b=lock_intent(name,user);claim(op,user,leg,token)
    if user==op.source:calls._deny()
    if op.status!="Offered":return {"status":op.status}
    if expired(op):save(op,"Cancelled");notify(op);return {"status":op.status}
    # The consultation recipient explicitly holds their own leg before
    # accepting. The original remote leg is already held by the source.
    ar,br=op.roles.split("-")
    held=bool(b.get(other(br)+"_held"))
    if user==op.target and not held:calls._deny()
    a,b=validate(op,a,b,held=held)
    if user==op.remote:op.remote_ok=1
    else:op.target_ok=1
    if op.remote_ok and op.target_ok:
        if not held:calls._deny()
        successor(op,a,b)
        save(op,"Commit");wake(op.name)
    else:save(op)
    notify(op)
    return {"status":op.status}

@frappe.whitelist(methods=["POST"])
def cancel(name,leg,token):
    user=sig.actor();op,a,b=lock_intent(name,user);claim(op,user,leg,token)
    if op.status=="Offered":save(op,"Cancelled");notify(op)
    elif op.status in FENCED:wake(op.name)
    return {"status":op.status}

def project(doc,user):
    op=intent(doc)
    if not op or op.status not in LIVE or doc.name not in (op.original,op.consult):return {}
    if user==op.source:
        return {"internal_transfer":{"name":op.name,"role":"source","status":op.status}}
    if (user,doc.name)==(op.remote,op.original):
        role="remote";peer=op.target;accepted=bool(op.remote_ok)
    elif (user,doc.name)==(op.target,op.consult):
        role="target";peer=op.remote;accepted=bool(op.target_ok)
    else:return {}
    return {"internal_transfer":{"name":op.name,"role":role,"status":op.status,
        "accepted":accepted,"peer_name":frappe.db.get_value("OneChat User",{"user":peer},"full_name") or peer,
        "remaining_seconds":max(0,int((get_datetime(op.deadline)-now_datetime()).total_seconds())) if op.deadline else 0}}

def handoff(doc,user,role,token):
    op=intent(doc)
    if not op or op.status not in (*FENCED,"Completed"):return None
    if doc.name==op.name:
        if op.status not in FENCED:return None
        sig.claim(doc,role,token,touch=False)
        row=sig.projection(doc,user)
        row["anchor_confirmed"]=False
        return row
    if doc.name not in (op.original,op.consult):return None
    if user==op.source and doc.status in state.FINAL:return None
    claim(op,user,doc.name,token)
    if op.status=="Completed":
        if user==op.source:return None
        next_doc,next_role=sig.locked(op.name,user)
        sig.claim(next_doc,next_role,token,touch=False)
        row=sig.projection(next_doc,user)
        row["transfer_from"]=doc.name
        if next_doc.status=="Connected":row["anchor_confirmed"]=True
        return row
    # The old browser must keep its retained WebRTC connection alive while
    # the durable successor is adopted. It may never resume on uncertainty.
    if doc.status in state.ACTIVE and sig.claim(doc,role,token):doc.save(ignore_permissions=True)
    row=sig.projection(doc,user)
    if user!=op.source:row["status"]="Connected"
    row["anchor_confirmed"]=False
    wake(op.name)
    return row

def finish_old(doc,source):
    if doc.status=="Connected":
        calls._apply(doc,"hangup",calls._role(doc,source));sig.notice(doc)

def fail_successor(op,a,b,next_doc,committed):
    if committed:
        # Retain the reservation while closure is uncertain.
        save(op,"Closing")
        try:
            if not next_doc or anchor.control(next_doc,"close").get("ok") is not True:return
            st=proof(op,control(op,"_status"))
            if st["present"]:return
        except SignalError:return
        for leg in (a,b):finish_old(leg,op.source)
    if next_doc and next_doc.status in state.ACTIVE:
        calls._apply(next_doc,"media_failed","service");sig.notice(next_doc)
    save(op,"Cancelled");notify(op)

def current_successor(doc,op):
    from onechat.collaboration import threads
    if not doc.thread or (doc.caller,doc.callee,doc.caller_claim,doc.callee_claim)!=(op.remote,op.target,op.remote_claim,op.target_claim):return False
    threads.lock_thread(doc.thread)
    return sig.current_membership(doc)


def recover(name):
    if not schema():return
    op,a,b=lock_intent(name)
    if op.status not in LIVE:return
    if op.status=="Offered":
        if expired(op) or a.status in state.FINAL or b.status in state.FINAL or not enabled():
            save(op,"Cancelled");notify(op)
        return
    next_doc=calls._lock(op.name)
    if not next_doc:
        # Never issue a splice without a durable successor.
        return
    try:st=proof(op,control(op,"_status"))
    except SignalError:return
    if op.status=="Closing":
        fail_successor(op,a,b,next_doc,True);return
    if op.status=="Commit":
        valid=False
        if not expired(op) and next_doc.status=="Connecting" and op.remote_ok and op.target_ok:
            try:
                a,b=validate(op,a,b,held=True,media=not st["committed"]);valid=True
            except (SignalError,frappe.PermissionError):pass
        if not valid:
            try:st=proof(op,control(op,"_abort"))
            except SignalError:return
            if st["committed"]:fail_successor(op,a,b,next_doc,True)
            elif st.get("aborted") is True:fail_successor(op,a,b,next_doc,False)
            return
        if not st["committed"]:
            try:st=proof(op,control(op,""))
            except SignalError:return
        if not connected(st,True):
            if st.get("aborted") is True:fail_successor(op,a,b,next_doc,False)
            elif st["committed"]:fail_successor(op,a,b,next_doc,True)
            return
        # Revalidate membership and exact claims after the signed effect.
        try:a,b=validate(op,a,b,held=True,media=False)
        except (SignalError,frappe.PermissionError):fail_successor(op,a,b,next_doc,True);return
        if expired(op) or not current_successor(next_doc,op):
            fail_successor(op,a,b,next_doc,True);return
        for leg in (a,b):finish_old(leg,op.source)
        next_doc.caller_media=next_doc.callee_media=1
        calls._apply(next_doc,"media_connected","service")
        if next_doc.status!="Connected":fail_successor(op,a,b,next_doc,True);return
        save(op,"Adopt");notify(op)
        return
    if op.status=="Adopt":
        if expired(op) or not enabled() or next_doc.status!="Connected" or not current_successor(next_doc,op) :
            fail_successor(op,a,b,next_doc,True);return
        if not (connected(st,True) or connected(st,False)):
            fail_successor(op,a,b,next_doc,True);return
        try:
            if st.get("held") is True:
                if anchor.control(next_doc,"resume").get("ok") is not True:return
            st=proof(op,control(op,"_status"))
        except SignalError:return
        if not connected(st,False):return
        next_doc.caller_held=next_doc.callee_held=0
        next_doc.hold_revision=int(next_doc.hold_revision or 0)+1
        next_doc.caller_seen=next_doc.callee_seen=now_datetime()
        next_doc.save(ignore_permissions=True)
        save(op,"Completed");notify(op);sig.notice(next_doc)

def sweep():
    if not schema():return
    for name in frappe.get_all(DOCTYPE,filters={"status":["in",list(LIVE)]},pluck="name",order_by="modified asc",limit_page_length=40):wake(name)
