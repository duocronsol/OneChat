"""Site-gated browser signaling; only authenticated participants/device claims.

No SDP persisted to the DB or emitted in events. Browser reports are not
independent media certification. Gate remains off pending device UAT.
"""
import frappe
import time
from frappe import _
from frappe.utils import cint,now_datetime,get_datetime
from onechat.calling import internal_sessions as calls,session_state as state,internal_signal_policy as policy
from onechat.collaboration import threads

def configured_ice(user):
    from onechat.calling.turn import ice_servers
    from onechat.calling.managed_relay import current
    relay=current()
    return ice_servers(relay["stun"],relay["turn"],relay["secret"],str(frappe.local.site)+":"+user)

def ready():
    from onechat.calling.internal_readiness import status_for
    return status_for(frappe.session.user)["enabled"]

def actor():
    user=frappe.session.user
    if not ready() or not calls._registered(user):
        calls._deny()
    return user

def notice(doc):
    for user in (doc.caller,doc.callee):
        if calls._registered(user):
            try: frappe.publish_realtime("onechat_internal_call",{},user=user,after_commit=True)
            except Exception: pass

def projection(doc,user):
    result=calls.public(doc)
    role=calls._role(doc,user)
    other=doc.callee if role=="caller" else doc.caller
    result.update(role=role,peer_name=frappe.db.get_value("OneChat User",{"user":other},"full_name") or other)
    from onechat.calling.hold_policy import projection as hold_projection
    result.update(hold_projection(doc,role))
    if getattr(doc,"anchored",0):result["anchored"]=True
    if getattr(doc,"waiting_source",None) and doc.status=="Ringing":
        result["waiting"]=True
        result["waiting_kind"]=doc.waiting_kind
        result["remaining_seconds"]=max(0,int((get_datetime(doc.deadline)-now_datetime()).total_seconds())) if doc.deadline else 0
    if getattr(doc,"transfer_intent",None):
        from onechat.calling.internal_transfer import project
        result.update(project(doc,user))
    if getattr(doc,"conference_intent",None):
        from onechat.calling.conference_conversion import projection as conversion_projection
        result.update(conversion_projection(doc,user))
    return result

def call_sequence(doc):
    from onechat.collaboration import keys
    return frappe.db.get_value(threads.ACTIVITY,keys.digest("onechat:call-activity:v1",doc.thread,doc.name),"activity_seq")

def current_membership(doc,lock=True):
    if not doc.thread or not all(calls._registered(u) for u in (doc.caller,doc.callee)):
        return False
    from onechat.collaboration import keys
    seq=call_sequence(doc)
    if not seq:
        return False
    for user in (doc.caller,doc.callee):
        ident=threads.identity(user)
        if not ident:
            return False
        row=frappe.db.get_value(threads.MEMBER,keys.member_key(doc.thread,ident),["active","joined_seq"],as_dict=True,for_update=lock)
        if not row or not row.active or int(seq)<=int(row.joined_seq or 0):
            return False
    return True

def terminate_revoked(doc):
    if doc.status in state.ACTIVE:
        if doc.status=="Ringing":
            calls._apply(doc,"cancel","caller")
        else:
            calls._apply(doc,"media_failed","service")
        clear(doc)
        notice(doc)

def authorize(doc,user,lock=True):
    if not doc or not doc.thread:
        calls._deny()
    role=calls._role(doc,user)
    _thread,_ident,member=threads.access(doc.thread,user,lock=lock)
    seq=call_sequence(doc)
    if not seq or int(seq)<=int(member.joined_seq or 0):
        calls._deny()
    return role,current_membership(doc,lock=lock)


def locked(name,user):
    doc=calls._lock(name)
    role,member_ok=authorize(doc,user)
    return finalize_lock(doc,role,member_ok)


def finalize_lock(doc,role,member_ok):
    if not member_ok:
        terminate_revoked(doc)
        return doc,role
    if doc.status in ("Ringing","Connecting") and doc.deadline and get_datetime(doc.deadline)<=now_datetime():
        calls._apply(doc,"expire","service")
        clear(doc)
        notice(doc)
    return doc,role


def retry_preflight(fn):
    """Only top-level RPC database preflights; never retry media effects.

    A failed MariaDB snapshot locking read requires a fresh transaction.
    Callers must not have performed an external effect or unrelated write.
    """
    for attempt in range(4):
        try:
            return fn()
        except (frappe.QueryDeadlockError,frappe.QueryTimeoutError):
            frappe.db.rollback()
            if attempt==3:raise
            time.sleep(0.04*(attempt+1))


def rpc_locked(name,user,lock_agent=False):
    def preflight():
        if actor()!=user:calls._deny()
        if lock_agent:
            from onechat.calling.reservations import lock_user
            lock_user(user)
        doc=calls._lock(name)
        role,member_ok=authorize(doc,user)
        return doc,role,member_ok
    return finalize_lock(*retry_preflight(preflight))


def token_digest(token):
    try:return policy.claim_digest(token)
    except ValueError:calls._deny()

def claim(doc,role,token,create=False,touch=True):
    digest=token_digest(token)
    field=role+"_claim"
    old=doc.get(field)
    if old and not policy.matches(old,token):
        calls._deny()
    changed=False
    if not old:
        if not create:
            calls._deny()
        doc.set(field,digest)
        changed=True
    if touch:
        now=now_datetime()
        seen=doc.get(role+"_seen")
        # Keep the 45-second lease without modifying the row every second.
        # Frappe/MariaDB snapshot isolation can reject concurrent locking
        # reads when the other participant just committed a heartbeat.
        if changed or not seen or (now-get_datetime(seen)).total_seconds()>=policy.HEARTBEAT_WRITE_SECONDS:
            doc.set(role+"_seen",now)
            changed=True
    return changed

def key(doc,kind):
    return "onechat:internal:signal:"+doc.name+":"+kind

def clear(doc):
    for kind in ("offer","answer"):
        frappe.cache().delete_value(key(doc,kind))

@frappe.whitelist(methods=["POST"])
def status():
    from onechat.calling.internal_readiness import status as readiness_status
    result=readiness_status()
    from onechat.calling import internal_pair,internal_anchor,attended
    if result.get("enabled") and internal_pair.enabled() and internal_anchor.available():
        result["internal_pair_ready"]=True
        result["internal_second_ready"]=True
        result["attended_ready"]=bool(attended.enabled() and attended.available())
        from onechat.calling import outbound_attended
        result["outbound_attended_ready"]=bool(outbound_attended.enabled() and outbound_attended.available())
        from onechat.calling import internal_transfer
        result["internal_transfer_ready"]=bool(internal_transfer.enabled() and internal_transfer.available())
        from onechat.calling import conference_conversion
        result["conference_conversion_ready"]=bool(conference_conversion.enabled() and conference_conversion.available())
    return result

@frappe.whitelist(methods=["POST"])
def start(extension:str,nonce:str,token:str,held_kind=None,held_name=None):
    user=actor()
    token_digest(token)
    def preflight():
        if actor()!=user:calls._deny()
        result=calls.create(user,extension,nonce,held_kind,held_name,token) if held_kind is not None or held_name is not None else calls.create(user,extension,nonce)
        doc=calls._lock(result["name"])
        role,member_ok=authorize(doc,user)
        return doc,role,member_ok
    doc,role=finalize_lock(*retry_preflight(preflight))
    if role!="caller" or doc.status not in state.ACTIVE:
        return projection(doc,user)
    claim(doc,role,token,create=True)
    doc.save(ignore_permissions=True)
    notice(doc)
    return projection(doc,user)

@frappe.whitelist(methods=["POST"])
def start_native(extension: str, nonce: str, token: str):
    """Phone-only entrypoint: never fall back to unanchored browser media."""
    if frappe.conf.get("onechat_native_internal_foreground_pilot") is not True:
        calls._deny()
    user = actor()
    token_digest(token)
    def preflight():
        if actor()!=user:calls._deny()
        result=calls.create(user,extension,nonce,require_anchor=True)
        doc=calls._lock(result["name"])
        role,member_ok=authorize(doc,user)
        return doc,role,member_ok
    doc,role=finalize_lock(*retry_preflight(preflight))
    if role != "caller" or not getattr(doc, "anchored", 0):
        calls._deny()
    if doc.status in state.ACTIVE:
        claim(doc, role, token, create=True)
        doc.save(ignore_permissions=True)
        notice(doc)
    return projection(doc, user)


@frappe.whitelist(methods=["POST"])
def close_native(nonce: str, token: str):
    """End a caller-owned attempt even if the native start response was lost."""
    import hashlib

    user = actor()
    if not isinstance(nonce, str) or not calls.NONCE.fullmatch(nonce):
        calls._deny()
    token_digest(token)
    name = hashlib.sha256(f"{user}\n{nonce}".encode()).hexdigest()
    doc, role = rpc_locked(name, user)
    if role != "caller" or not getattr(doc, "anchored", 0):
        calls._deny()
    return action(name, token, "cancel" if doc.status == "Ringing" else "hangup")


@frappe.whitelist(methods=["POST"])
def incoming():
    user=actor()
    rows=frappe.get_all(calls.DOCTYPE,filters={"callee":user,"status":"Ringing","deadline":[">",now_datetime()]},
        pluck="name",order_by="creation desc",limit_page_length=5)
    result=[]
    for name in rows:
        try:
            # Listing is advisory, not a reservation. No row/thread locks,
            # expiry or heartbeat writes on the frequent ringing poll.
            doc=frappe.get_doc(calls.DOCTYPE,name)
            role,member_ok=authorize(doc,user,lock=False)
        except (frappe.PermissionError,frappe.DoesNotExistError):
            continue
        if member_ok and doc.status=="Ringing" and doc.deadline and get_datetime(doc.deadline)>now_datetime():
            result.append(projection(doc,user))
    return {"rows":result}

@frappe.whitelist(methods=["POST"])
def action(name:str,token:str,op:str,held_kind=None,held_name=None):
    user=actor()
    if op not in ("accept","reject","cancel","hangup"):
        calls._deny()
    doc,role=rpc_locked(name,user,lock_agent=op=="accept")
    if getattr(doc,"transfer_intent",None):
        from onechat.calling.internal_transfer import guard
        guard(doc)
    if getattr(doc,"conference_intent",None):
        from onechat.calling.conference_conversion import guard as conversion_guard
        conversion_guard(doc)
    if doc.status in state.FINAL:
        return projection(doc,user)
    if op=="accept" and role=="callee" and doc.status in ("Connecting","Connected"):
        claim(doc,role,token)
        doc.save(ignore_permissions=True)
        return projection(doc,user)
    if op in ("accept","reject") and (role!="callee" or doc.status!="Ringing"):
        calls._deny()
    if op=="accept" and (getattr(doc,"waiting_source",None) or held_kind is not None or held_name is not None):
        from onechat.calling.internal_waiting import validate
        validate(doc,user,token,held_kind,held_name)
    claim(doc,role,token,create=op in ("accept","reject"))
    calls._apply(doc,op,role)
    if doc.status in state.FINAL:
        clear(doc)
    notice(doc)
    return projection(doc,user)

@frappe.whitelist(methods=["POST"])
def set_hold(name:str,token:str,held,revision):
    """Only the claimed participant can change their own hold; no new leg."""
    from onechat.calling.hold_policy import change
    user=actor()
    doc,role=rpc_locked(name,user,lock_agent=True)
    if getattr(doc,"transfer_intent",None):
        from onechat.calling.internal_transfer import guard
        guard(doc)
    if getattr(doc,"conference_intent",None):
        from onechat.calling.conference_conversion import guard as conversion_guard
        conversion_guard(doc)
    if doc.status in state.FINAL:
        return projection(doc,user)
    if doc.status!="Connected":
        calls._deny()
    claim(doc,role,token)
    try:
        updates=change(doc,role,held,revision)
    except ValueError:
        frappe.throw(_("Invalid hold request."))
    if updates:
        if getattr(doc,"anchored",0):
            from onechat.calling import internal_anchor
            desired=bool(updates.get("caller_held",doc.caller_held) or updates.get("callee_held",doc.callee_held))
            if not updates.get(role+"_held",doc.get(role+"_held")):
                from onechat.calling.internal_pair import resume_internal
                resume_internal(doc,user,token)
            internal_anchor.confirm_hold(doc,desired)
        doc.update(updates)
    doc.save(ignore_permissions=True)
    if updates:
        notice(doc)
    result=projection(doc,user)
    if getattr(doc,"anchored",0):
        from onechat.calling import internal_anchor
        from onechat.calling.signaling import SignalError
        try:
            result["anchor_confirmed"]=internal_anchor.connected(internal_anchor.control(doc,"status"),held=bool(doc.caller_held or doc.callee_held))
        except SignalError:result["anchor_confirmed"]=False
    return result


@frappe.whitelist(methods=["POST"])
def ice_config(name:str,token:str):
    user=actor()
    doc,role=rpc_locked(name,user)
    if doc.status not in state.ACTIVE:
        calls._deny()
    # Authorization still locks the session and checks current membership.
    # ICE configuration is read-only; never update the heartbeat here.
    claim(doc,role,token,touch=False)
    return configured_ice(user)

@frappe.whitelist(methods=["POST"])
def put_description(name:str,token:str,kind:str,sdp:str):
    user=actor()
    doc,role=rpc_locked(name,user)
    if getattr(doc,"anchored",0) or doc.status not in ("Ringing","Connecting") or kind!=("offer" if role=="caller" else "answer"):
        calls._deny()
    if kind=="answer" and doc.status!="Connecting":
        calls._deny()
    changed=claim(doc,role,token)
    try: value=policy.validate_sdp(sdp)
    except ValueError: frappe.throw(_("Invalid audio description."))
    old=frappe.cache().get_value(key(doc,kind))
    if old and old!=value:
        calls._deny()
    if not old:
        frappe.cache().set_value(key(doc,kind),value,expires_in_sec=90)
    if changed:
        doc.save(ignore_permissions=True)
    if not old:
        notice(doc)
    return {"ok":True}

@frappe.whitelist(methods=["POST"])
def anchor_offer(name:str,token:str,sdp:str):
    from onechat.calling import internal_anchor
    from onechat.calling.signaling import SignalError
    user=actor()
    doc,role=rpc_locked(name,user)
    if getattr(doc,"transfer_intent",None):
        from onechat.calling.internal_transfer import guard
        guard(doc)
    if getattr(doc,"conference_intent",None):
        from onechat.calling.conference_conversion import guard as conversion_guard
        conversion_guard(doc)
    if not internal_anchor.anchored(doc) or not internal_anchor.configured() or doc.status not in ("Ringing","Connecting") or (role=="callee" and doc.status!="Connecting"):calls._deny()
    changed=claim(doc,role,token)
    try:policy.validate_sdp(sdp)
    except ValueError:calls._deny()
    answer=internal_anchor.control(doc,role+"_offer",sdp).get("sdp")
    if not isinstance(answer,str) or not answer.startswith("v=0"):raise SignalError("Internal media unavailable.")
    if changed:doc.save(ignore_permissions=True)
    return {"sdp":answer}

@frappe.whitelist(methods=["POST"])
def poll(name:str,token:str,media=0):
    user=actor()
    doc,role=rpc_locked(name,user)
    if getattr(doc,"conference_intent",None):
        from onechat.calling.conference_conversion import handoff as conversion_handoff
        result=conversion_handoff(doc,user,role,token)
        if result is not None:return result
    if getattr(doc,"transfer_intent",None):
        from onechat.calling.internal_transfer import handoff
        result=handoff(doc,user,role,token)
        if result is not None:return result
    if doc.status in state.FINAL:
        clear(doc)
        return projection(doc,user)
    changed=claim(doc,role,token)
    if getattr(doc,"anchored",0):
        from onechat.calling import internal_anchor
        from onechat.calling.signaling import SignalError
        proof=None
        # Only the sidecar can certify the initial two-peer connection.
        # Established calls use sparse heartbeat checks to bound load.
        if doc.status=="Connecting" or (doc.status=="Connected" and changed):
            try:proof=internal_anchor.control(doc,"status")
            except SignalError:pass
        if doc.status=="Connecting" and doc.caller_claim and doc.callee_claim and internal_anchor.connected(proof,held=False):
            doc.caller_media=doc.callee_media=1
            calls._apply(doc,"media_connected","service")
            notice(doc)
        elif changed:doc.save(ignore_permissions=True)
        result=projection(doc,user)
        if proof is not None:
            result["anchor_confirmed"]=internal_anchor.connected(proof,held=bool(doc.caller_held or doc.callee_held))
        elif doc.status=="Connected" and changed:
            result["anchor_confirmed"]=False
        return result
    if (cint(media)==1 and doc.status in ("Connecting","Connected") and
        (doc.status=="Connected" or (frappe.cache().get_value(key(doc,"offer")) and frappe.cache().get_value(key(doc,"answer"))))):
        if not doc.get(role+"_media"):
            doc.set(role+"_media",1)
            changed=True
    if doc.status=="Connecting" and doc.caller_media and doc.callee_media and frappe.cache().get_value(key(doc,"offer")) and frappe.cache().get_value(key(doc,"answer")):
        # Both claimed browsers report connected audio. This is not
        # an independent RTP/media-side proof, hence opt-in rollout.
        calls._apply(doc,"media_connected","service")
        clear(doc)
        notice(doc)
    elif changed:
        doc.save(ignore_permissions=True)
    result=projection(doc,user)
    if doc.status=="Connecting":
        result["description"]=frappe.cache().get_value(key(doc,"answer" if role=="caller" else "offer"))
    return result

def expire_revoked():
    """Sweep active sessions in pages. The scheduler owns commits."""
    if not frappe.db.table_exists(calls.DOCTYPE) or not threads.ready():
        return
    cursor=""
    while True:
        names=frappe.get_all(calls.DOCTYPE,filters={"status":["in",list(state.ACTIVE)],"name":[">",cursor]},
            pluck="name",order_by="name asc",limit_page_length=100)
        if not names:
            break
        for name in names:
            try:
                doc=calls._lock(name)
                if doc and doc.status in state.ACTIVE and doc.thread:
                    threads.lock_thread(doc.thread)
                    if not current_membership(doc):
                        terminate_revoked(doc)
                frappe.db.commit()
            except Exception:
                frappe.db.rollback()
        cursor=names[-1]
        if len(names)<100:
            break

def expire_connected():
    """Release orphaned claimed pilot calls; never touch unclaimed legacy rows."""
    if not frappe.db.table_exists(calls.DOCTYPE) or not frappe.db.has_column(calls.DOCTYPE,"caller_claim"):
        return
    from frappe.utils import add_to_date
    cutoff=add_to_date(now_datetime(),seconds=-policy.HEARTBEAT_SECONDS)
    rows=frappe.get_all(calls.DOCTYPE,filters={"status":"Connected","caller_claim":["is","set"]},
        or_filters={"caller_seen":["<",cutoff],"callee_seen":["<",cutoff]},
        pluck="name",limit_page_length=100)
    for name in rows:
        try:
            doc=calls._lock(name)
            if doc and doc.status=="Connected" and doc.caller_claim and (
                not doc.caller_seen or not doc.callee_seen or min(get_datetime(doc.caller_seen),get_datetime(doc.callee_seen))<cutoff):
                calls._apply(doc,"media_failed","service")
                clear(doc)
                notice(doc)
            frappe.db.commit()
        except Exception:
            frappe.db.rollback()
