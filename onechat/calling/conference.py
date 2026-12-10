"""Authenticated, durable internal group conference coordinator.

A conversation member must explicitly accept on one browser before the
signed sidecar is allowed to activate that participant. User locks serialize
capacity across transports; room and conversation locks fence membership.
No provider call, SDP persistence, recording or arbitrary participant scope.
"""
import secrets

import frappe
from frappe import _
from frappe.utils import now_datetime, add_to_date, get_datetime

from onechat.calling import conference_media as media, internal_signal as sig, internal_signal_policy as device, reservations as reservations
from onechat.calling.signaling import SignalError
from onechat.collaboration import threads, keys, activity, channel_policy

ROOM = "OneChat Conference"
PART = "OneChat Conference Participant"
CAPACITY = ("Connecting", "Connected", "Closing")
LIVE = ("Invited", *CAPACITY)
TERMINAL = ("Declined", "Left", "Expired")
MAX_PARTICIPANTS = 4
MAX_ADMISSIONS = 16
LEASE = 45
CLOSE_FENCE = 125
INVITE_SECONDS = 60
ROOM_SECONDS = 2 * 60 * 60

def deny(message=None):
    frappe.throw(_(message or "Conference is unavailable."), frappe.PermissionError)

def schema():
    return frappe.db.table_exists(ROOM) and frappe.db.table_exists(PART)

def busy(user, locking=False, exclude_room=None):
    if not user or not schema():
        return False
    q="select name from `tabOneChat Conference Participant` where user=%s and status in ('Connecting','Connected','Closing')"
    args=(user,)
    if exclude_room:q+=" and conference!=%s";args+=(exclude_room,)
    return bool(frappe.db.sql(q+(" for update" if locking else ""),args))

def actor():
    user = frappe.session.user
    if not schema() or not sig.ready() or not threads.registered(user):
        deny()
    return user

def now():
    return now_datetime()

def due(row, moment=None):
    return not row.deadline or get_datetime(row.deadline) <= (moment or now())

def pkey(room, user):
    return keys.digest("onechat:conference-participant:v1", room, user)

def lock_room(name):
    if not isinstance(name, str) or not media.ROOM.fullmatch(name):
        deny()
    if not frappe.db.get_value(ROOM, name, "name", for_update=True):
        deny()
    return frappe.get_doc(ROOM, name, for_update=True)

def lock_part(room, user):
    name = pkey(room.name, user)
    if not frappe.db.get_value(PART, name, "name", for_update=True):
        deny()
    return frappe.get_doc(PART, name, for_update=True)

def parts(room):
    names = frappe.db.sql("select name from `tabOneChat Conference Participant` where conference=%s order by name for update", (room.name,))
    if len(names) > MAX_ADMISSIONS:
        deny()
    return [frappe.get_doc(PART, n[0], for_update=True) for n in names]

def member(room, doc, user, row=None):
    # Caller holds the thread lock. A removal/rejoin never restores an old
    # invitation; channel restrictions and enabled agent status also apply.
    if not threads.registered(user) or not channel_policy.eligible(doc, user):
        return None
    ident = threads.identity(user)
    if not ident:
        return None
    m = frappe.db.get_value(threads.MEMBER, keys.member_key(doc.name, ident), ["active", "joined_seq"], as_dict=True, for_update=True)
    if not m or not m.active or int(m.joined_seq or 0) >= int(room.activity_seq):
        return None
    if row is not None and int(row.membership_seq or 0) != int(m.joined_seq or 0):
        return None
    return m

def claim_value(token):
    try:
        return device.claim_digest(token)
    except ValueError:
        deny()

def check_claim(row, token):
    if not device.matches(row.claim_digest, token):
        deny()

def notify(room, rows):
    for row in rows:
        if threads.registered(row.user):
            try:
                frappe.publish_realtime("onechat_conference", {}, user=row.user, after_commit=True)
            except Exception:
                pass

def project(room, doc):
    ident = frappe.db.get_value(threads.IDENTITY, {"user": room.host}, "name")
    name = keys.digest("onechat:conference-activity:v1", doc.name, room.name)
    status = "Completed" if room.status == "Completed" else "Connecting"
    if room.status == "Open" and frappe.db.exists(PART, {"conference": room.name, "status": "Connected"}):
        status = "Connected"
    if room.status == "Closing":
        status = "Closing"
    item = activity.append(doc, name, "Conference", ident, call_status=status)
    if item.call_status != status:
        frappe.db.set_value(threads.ACTIVITY, item.name, "call_status", status)
        doc.last_activity = now()
        doc.save(ignore_permissions=True)
    activity.invalidate(doc)
    return item.activity_seq

def new_part(room, user, membership, status, token=None):
    return frappe.get_doc({
        "doctype": PART, "record_key": pkey(room.name, user), "conference": room.name,
        "user": user, "membership_seq": int(membership.joined_seq or 0),
        "candidate": secrets.token_hex(16), "claim_digest": claim_value(token) if token else None,
        "status": status, "deadline": add_to_date(now(), seconds=LEASE if status == "Connecting" else INVITE_SECONDS),
        "media_revision": 0, "muted": 0, "held": 0,
    }).insert(ignore_permissions=True)

def available_user(user):
    from onechat.calling import extensions
    return bool(reservations.available_agent(user) and frappe.db.get_value(extensions.DOCTYPE, user, "extension") and not frappe.db.get_value(extensions.DOCTYPE, user, "internal_dnd"))

def projection(room, doc, row, rows=None):
    # Only actual participants who still have the original membership epoch
    # are returned; neither candidate ids nor device digests leave the server.
    if not member(room, doc, row.user, row):
        deny()
    members=[]
    for p in rows if rows is not None else parts(room):
        if member(room, doc, p.user, p):
            members.append({"user":p.user,"name":frappe.db.get_value("OneChat User",{"user":p.user},"full_name") or p.user,
                "status":p.status,"self":p.user==row.user,"muted":bool(p.muted),"held":bool(p.held)})
    return {"name":room.name,"thread":room.thread,"title":doc.title or _("Conference"),"host":room.host==row.user,
        "status":row.status,"room_status":room.status,"revision":int(row.media_revision or 0),
        "muted":bool(row.muted),"held":bool(row.held),"participants":members,
        "capacity":MAX_PARTICIPANTS,"remaining_seconds":max(0,int((get_datetime(row.deadline)-now()).total_seconds())) if row.deadline else 0}

def proof(row, value):
    return isinstance(value,dict) and value.get("candidate")==row.candidate

def signed_status(room,row):
    st=media.control(room.name,"status",row.candidate)
    if not proof(row,st) or type(st.get("present")) is not bool:
        raise SignalError("Invalid conference media proof.")
    return st

def close_part(room,row,status="Left"):
    """Keep uncertain ownership reserved until exact absence or the bounded
    signed-envelope + media lease fence. No heartbeat after Closing."""
    if row.status in TERMINAL:
        return True
    if row.status=="Invited":
        row.status=status
        row.deadline=None
        row.save(ignore_permissions=True)
        return True
    if row.status!="Closing":
        row.status="Closing"
        row.deadline=add_to_date(now(),seconds=CLOSE_FENCE)
        row.save(ignore_permissions=True)
    # Remove also tombstones a never-reserved seat in an existing media room.
    try:
        result=media.control(room.name,"remove",row.candidate)
        absent=result.get("ok") is True and signed_status(room,row).get("present") is False
    except SignalError:
        # A signed absence alone does not fence a delayed first reserve.
        absent=False
    if absent or due(row):
        row.status=status
        row.deadline=None
        row.save(ignore_permissions=True)
        return True
    return False

def close_room(room,doc,rows):
    if room.status=="Completed":
        return
    room.status="Closing"
    room.save(ignore_permissions=True)
    for row in rows:
        if row.status in LIVE and row.status!="Closing":
            if row.status=="Invited":
                row.status="Expired";row.deadline=None
            else:
                row.status="Closing";row.deadline=add_to_date(now(),seconds=CLOSE_FENCE)
            row.save(ignore_permissions=True)
    try:
        closed=media.control(room.name,"close").get("ok") is True
    except SignalError:
        closed=False
    if closed or all(p.status not in CAPACITY or due(p) for p in rows):
        for p in rows:
            if p.status in LIVE:
                p.status="Left";p.deadline=None;p.save(ignore_permissions=True)
        room.status="Completed";room.ended_at=now();room.save(ignore_permissions=True)
    project(room,doc);notify(room,rows)

def enforce(room,doc,rows):
    """Recheck roster before renewing any media. A lost host closes the
    room; other revoked/expired seats are removed. An uncertain removal
    stops renewal for the room until it is resolved."""
    host=next((p for p in rows if p.user==room.host),None)
    if room.status!="Open" or get_datetime(room.ends_at)<=now() or not host or host.status in TERMINAL or host.status=="Closing" or not member(room,doc,host.user,host) or due(host):
        close_room(room,doc,rows)
        return False
    clean=True
    changed=False
    for p in rows:
        if p.user==room.host or p.status not in LIVE:
            continue
        if p.status=="Closing" or due(p) or not member(room,doc,p.user,p):
            clean=close_part(room,p,"Expired") and clean
            changed=True
    if changed:
        project(room,doc);notify(room,rows)
    return clean

def locked(name,user,token=None,*,require_claim=True):
    reservations.lock_user(user)
    room=lock_room(name)
    from onechat.calling.conference_conversion import room_ready
    if not room_ready(name):deny()
    row=lock_part(room,user)
    doc=threads.lock_thread(room.thread)
    if not member(room,doc,user,row):
        deny()
    if require_claim:
        check_claim(row,token)
    return room,doc,row,parts(room)

def invite_list(value):
    if isinstance(value,str):
        try:value=frappe.parse_json(value)
        except (ValueError,TypeError):deny()
    if not isinstance(value,list) or not 1<=len(value)<=MAX_PARTICIPANTS-1 or not all(isinstance(u,str) and 0<len(u)<=140 for u in value) or len(set(value))!=len(value):
        deny("Choose one to three distinct conversation members.")
    return value

@frappe.whitelist(methods=["POST"])
def status():
    from onechat.workspace.session import require_app_user
    require_app_user()
    if not schema() or not sig.ready():
        return {"enabled":False}
    return {"enabled":media.available(),"capacity":MAX_PARTICIPANTS}

@frappe.whitelist(methods=["POST"])
def start(thread,participants,nonce,token):
    user=actor()
    targets=invite_list(participants)
    if user in targets or not isinstance(nonce,str) or not keys.NONCE.fullmatch(nonce) or not isinstance(thread,str) or not keys.KEY.fullmatch(thread):
        deny()
    claim_value(token)
    if not media.available():
        deny("Conference media is unavailable.")
    reservations.lock_user(user)
    name=keys.digest("onechat:conference:v1",thread,user,nonce)
    if frappe.db.get_value(ROOM,name,"name",for_update=True):
        room=lock_room(name);row=lock_part(room,user);doc=threads.lock_thread(room.thread)
        check_claim(row,token)
        if room.host!=user:deny()
        return projection(room,doc,row)
    if reservations.capacity_conflict(user,"",now(),locking=True) or not available_user(user):
        deny("Finish your current call first or set your availability to Available.")
    doc,ident,host_member=threads.access(thread,user,lock=True)
    if doc.kind not in ("Group","Channel"):
        deny("Start the conference from a group or channel.")
    target_members={}
    for target in targets:
        if not available_user(target):deny("A selected agent is unavailable.")
        if not threads.registered(target) or not channel_policy.eligible(doc,target):deny()
        target_members[target]=threads.membership(thread,threads.identity(target),True)
    room=frappe.get_doc({"doctype":ROOM,"record_key":name,"thread":thread,"host":user,"status":"Open",
        "activity_seq":int(doc.activity_seq or 0)+1,"ends_at":add_to_date(now(),seconds=ROOM_SECONDS)}).insert(ignore_permissions=True)
    row=new_part(room,user,host_member,"Connecting",token)
    rows=[row,*[new_part(room,target,target_members[target],"Invited") for target in targets]]
    if project(room,doc)!=room.activity_seq:
        deny()
    # Invitations appear only after the host's signed connection proof.
    return projection(room,doc,row,rows)

@frappe.whitelist(methods=["POST"])
def start_from_directory(participants,nonce,token):
    """Explicit phonebook conference creates a private group in the same
    transaction. No existing conversation is silently widened or reused."""
    user=actor()
    targets=invite_list(participants)
    if len(targets)<2 or user in targets or not isinstance(nonce,str) or not keys.NONCE.fullmatch(nonce):
        deny("Choose two or three distinct agents for a conference.")
    claim_value(token)
    if not media.available():deny("Conference media is unavailable.")
    reservations.lock_user(user)
    if any(not threads.registered(u) or not available_user(u) for u in targets):deny("A selected agent is unavailable.")
    thread=threads.create_group(user,targets,_("Conference call"),"Group",nonce)
    doc,ident,_member=threads.access(thread,user,lock=True)
    expected={user,*targets}
    if {p["user"] for p in threads.describe(doc,ident)["members"]}!=expected:
        deny("The selected conference roster has changed.")
    return start(thread,targets,nonce,token)

@frappe.whitelist(methods=["POST"])
def incoming():
    user=actor()
    result=[]
    candidates=frappe.get_all(PART,filters={"user":user,"status":"Invited","deadline":[">",now()]},
        fields=["conference"],order_by="creation desc",limit_page_length=12)
    from onechat.calling.conference_conversion import room_ready
    for candidate in candidates:
        if not room_ready(candidate.conference):continue
        room=frappe.get_doc(ROOM,candidate.conference)
        if room.status!="Open" or get_datetime(room.ends_at)<=now():continue
        host=frappe.db.get_value(PART,pkey(room.name,room.host),["status","deadline","membership_seq"],as_dict=True)
        if not host or host.status!="Connected" or due(host):continue
        doc=frappe.get_doc(threads.THREAD,room.thread)
        row=frappe.get_doc(PART,pkey(room.name,user))
        if not threads.registered(room.host) or not channel_policy.eligible(doc,room.host):continue
        host_ident=threads.identity(room.host)
        hm=frappe.db.get_value(threads.MEMBER,keys.member_key(doc.name,host_ident),["active","joined_seq"],as_dict=True) if host_ident else None
        if not hm or not hm.active or int(hm.joined_seq or 0)!=int(host.membership_seq or 0):continue
        # Read-only current membership; do not lock every room for discovery.
        if not threads.registered(user) or not channel_policy.eligible(doc,user):continue
        ident=threads.identity(user)
        m=frappe.db.get_value(threads.MEMBER,keys.member_key(doc.name,ident),["active","joined_seq"],as_dict=True) if ident else None
        if not m or not m.active or int(m.joined_seq or 0)!=int(row.membership_seq or 0) or int(m.joined_seq or 0)>=room.activity_seq:continue
        result.append({"name":room.name,"thread":room.thread,"title":doc.title or _("Conference"),
            "host_name":frappe.db.get_value("OneChat User",{"user":room.host},"full_name") or room.host})
    return {"rows":result}

@frappe.whitelist(methods=["POST"])
def accept(name,token):
    user=actor();claim=claim_value(token)
    if not media.available():deny()
    # User lock first; capacity check must be before claiming the invitation.
    reservations.lock_user(user)
    room,doc,row,rows=locked(name,user,require_claim=False)
    if row.status in ("Connecting","Connected"):
        check_claim(row,token)
        return projection(room,doc,row,rows)
    host=next((p for p in rows if p.user==room.host),None)
    if row.status!="Invited" or due(row) or room.status!="Open" or not host or host.status!="Connected" or not enforce(room,doc,rows):
        return {"status":"Expired"}
    if reservations.capacity_conflict(user,"",now(),locking=True) or not available_user(user):
        deny("Finish your current call first or set your availability to Available.")
    row.status="Connecting";row.claim_digest=claim;row.deadline=add_to_date(now(),seconds=LEASE)
    row.save(ignore_permissions=True)
    notify(room,rows)
    return projection(room,doc,row,rows)

@frappe.whitelist(methods=["POST"])
def decline(name):
    user=actor();room,doc,row,rows=locked(name,user,require_claim=False)
    if row.status=="Invited":
        row.status="Declined";row.deadline=None;row.save(ignore_permissions=True);notify(room,rows)
    return {"ok":True}

@frappe.whitelist(methods=["POST"])
def ice_config(name,token):
    user=actor();room,doc,row,rows=locked(name,user,token)
    if room.status!="Open" or row.status!="Connecting" or due(row):deny()
    return sig.configured_ice(user)

@frappe.whitelist(methods=["POST"])
def offer(name,token,sdp):
    user=actor();room,doc,row,rows=locked(name,user,token)
    if room.status!="Open" or row.status!="Connecting" or not enforce(room,doc,rows) or due(row):
        return {"status":"Expired"}
    try:sdp=device.validate_sdp(sdp)
    except ValueError:deny()
    if not any(" typ relay" in line for line in sdp.splitlines() if line.startswith("a=candidate:")):deny("A secure relay candidate is required.")
    try:
        if media.control(room.name,"reserve",row.candidate).get("ok") is not True:raise SignalError("Media reservation unavailable.")
        result=media.control(room.name,"offer",row.candidate,sdp=sdp)
        if not isinstance(result.get("sdp"),str):raise SignalError("Conference media negotiation failed.")
        return {"sdp":result["sdp"]}
    except SignalError:
        # Do not raise and roll back the durable closure fence.
        if room.host==user:close_room(room,doc,rows)
        else:close_part(room,row,"Expired");notify(room,rows)
        return {"status":"Expired"}

def sync_connected(row,st):
    if not (proof(row,st) and st.get("present") is True and st.get("active") is True and st.get("connected") is True
        and type(st.get("revision")) is int and 1<=st["revision"]<=10000 and st.get("action") in media.ACTIONS
        and type(st.get("muted")) is bool and type(st.get("held")) is bool):
        raise SignalError("Conference connection not confirmed.")
    if st["revision"]<int(row.media_revision or 0):
        raise SignalError("Stale conference media proof.")
    # Persist state transitions immediately; refresh the DB lease at most
    # every five seconds rather than writing on every browser heartbeat.
    changed=(row.status!="Connected" or int(row.media_revision or 0)!=st["revision"] or bool(row.muted)!=st["muted"] or bool(row.held)!=st["held"])
    moment=now()
    if changed or not row.deadline or get_datetime(row.deadline)<=add_to_date(moment,seconds=LEASE-5):
        row.status="Connected";row.media_revision=st["revision"];row.media_action=st["action"];row.muted=st["muted"];row.held=st["held"]
        row.deadline=add_to_date(moment,seconds=LEASE)
        row.save(ignore_permissions=True)

@frappe.whitelist(methods=["POST"])
def poll(name,token):
    user=actor();room,doc,row,rows=locked(name,user,token)
    if row.status not in ("Connecting","Connected") or not enforce(room,doc,rows):
        return {"status":"Expired"}
    was_connecting=row.status=="Connecting"
    try:
        st=signed_status(room,row) if was_connecting else None
        if was_connecting and not st.get("present"):raise SignalError("Conference media expired.")
        if was_connecting and not st.get("active"):
            if not st.get("connected"):
                return projection(room,doc,row,rows)
            media.control(room.name,"command",row.candidate,revision=1,action="activate")
        st=media.control(room.name,"heartbeat",row.candidate)
        sync_connected(row,st)
    except SignalError:
        if room.host==user:close_room(room,doc,rows)
        else:close_part(room,row,"Expired");notify(room,rows)
        return {"status":"Expired"}
    if was_connecting:
        if room.host==user:
            for p in rows:
                if p.status=="Invited":
                    p.deadline=add_to_date(now(),seconds=INVITE_SECONDS);p.save(ignore_permissions=True)
        project(room,doc);notify(room,rows)
    return projection(room,doc,row,rows)

@frappe.whitelist(methods=["POST"])
def command(name,token,action,revision):
    user=actor();room,doc,row,rows=locked(name,user,token)
    if row.status!="Connected" or not enforce(room,doc,rows):
        return {"status":"Expired"}
    if action not in ("mute","unmute","hold","resume") or type(revision) not in (int,str) or not str(revision).isdigit() or len(str(revision))>5:
        deny()
    rev=int(revision)
    if rev<1 or rev>10000:deny()
    try:
        st=signed_status(room,row)
        if st.get("revision")==rev and st.get("action")==action:
            sync_connected(row,st)
        elif st.get("revision")==rev-1 and int(row.media_revision or 0)<=rev-1:
            media.control(room.name,"command",row.candidate,revision=rev,action=action)
            confirmed=signed_status(room,row)
            if confirmed.get("revision")!=rev or confirmed.get("action")!=action:raise SignalError("Conference command not confirmed.")
            sync_connected(row,confirmed)
        else:
            return {"status":"Conflict","revision":int(row.media_revision or 0)}
    except SignalError:
        if room.host==user:close_room(room,doc,rows)
        else:close_part(room,row,"Expired");notify(room,rows)
        return {"status":"Expired"}
    notify(room,rows)
    return projection(room,doc,row,rows)

@frappe.whitelist(methods=["POST"])
def roster(name,token):
    user=actor();room,doc,row,rows=locked(name,user,token)
    if room.host!=user or row.status!="Connected" or room.status!="Open":deny()
    if len(rows)>=MAX_ADMISSIONS or sum(p.status in LIVE for p in rows)>=MAX_PARTICIPANTS:
        return {"rows":[]}
    existing={p.user for p in rows}
    result=[]
    for p in threads.describe(doc,threads.identity(user))["members"]:
        if p["user"] not in existing and member(room,doc,p["user"]) and available_user(p["user"]):
            result.append({"user":p["user"],"name":p["name"]})
    return {"rows":result}

@frappe.whitelist(methods=["POST"])
def invite(name,token,target):
    user=actor();room,doc,row,rows=locked(name,user,token)
    if room.host!=user or row.status!="Connected" or not enforce(room,doc,rows):
        deny()
    if not isinstance(target,str) or target==user or len(target)>140 or any(p.user==target for p in rows) or len(rows)>=MAX_ADMISSIONS or sum(p.status in LIVE for p in rows)>=MAX_PARTICIPANTS:
        deny("The conference is full or this member has already been invited.")
    m=member(room,doc,target)
    if not m or not available_user(target):deny()
    p=new_part(room,target,m,"Invited")
    rows.append(p);notify(room,rows)
    return projection(room,doc,row,rows)

@frappe.whitelist(methods=["POST"])
def remove(name,token,target):
    user=actor();room,doc,row,rows=locked(name,user,token)
    if room.host!=user or row.status!="Connected" or room.status!="Open" or target==user:deny()
    p=next((p for p in rows if p.user==target),None)
    if not p:deny()
    confirmed=close_part(room,p)
    notify(room,rows)
    return {"ok":confirmed,"conference":projection(room,doc,row,rows)}

@frappe.whitelist(methods=["POST"])
def leave(name,token):
    # Exact authenticated owner may always release their own capacity even
    # after membership revocation, without receiving any roster projection.
    from onechat.workspace.session import require_app_user
    require_app_user()
    user=frappe.session.user
    if not schema():return {"ok":True}
    reservations.lock_user(user)
    room=lock_room(name);row=lock_part(room,user);check_claim(row,token)
    doc=threads.lock_thread(room.thread);rows=parts(room)
    if room.host==user:close_room(room,doc,rows)
    else:close_part(room,row);project(room,doc);notify(room,rows)
    return {"ok":True}

def sweep():
    if not schema():return
    # Bounded maintenance; only open rooms with a due participant or room
    # deadline, and closing rooms. No provider API, no polling idle history.
    names=frappe.db.sql("""select distinct c.name,c.host from `tabOneChat Conference` c
        left join `tabOneChat Conference Participant` p on p.conference=c.name
        where c.status='Closing' or (c.status='Open' and (c.ends_at<=%s or (p.status in ('Invited','Connecting','Connected','Closing') and p.deadline<=%s)))
        order by c.name limit 40""",(now(),now()))
    for name,host in names:
        try:
            reservations.lock_user(host)
            room=lock_room(name);doc=threads.lock_thread(room.thread);rows=parts(room)
            enforce(room,doc,rows)
            frappe.db.commit()
        except Exception:
            frappe.db.rollback()
