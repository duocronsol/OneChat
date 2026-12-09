"""Private, dormant provider leg coordinator. No live routing, RPC or scheduler.

The caller must run trusted lifecycle operations on committed race records.
No raw handset number or SDP is persisted. The provider POST is one-shot
after a committed claim. Ambiguous responses never trigger a repeat dial.
"""
import hmac
import time
import re
import frappe
from frappe.utils import now_datetime,add_to_date,get_datetime
from onechat.calling import mobile_race as race,mobile_race_store as store,mobile_media as media,mobile_executor as executor,mobile_readiness as readiness,outbound_contract as contract
from onechat.collaboration.keys import digest
from onechat.calling.signaling import SignalError

DOCTYPE="OneChat Mobile Provider Leg"
WAITING=("Dispatching","Dialing","Ringing","Connecting")
CLEANUP=("Ending","Unknown","Closed")
PHONE=re.compile(r"[0-9]{1,64}\Z")
VERSION=re.compile(r"v[0-9]{1,3}\.[0-9]{1,2}\Z")

def ready():
    return store.ready() and frappe.db.table_exists(DOCTYPE)

def approved_accounts(value):
    if not isinstance(value,list) or not 1<=len(value)<=100 or any(not isinstance(x,str) or not 1<=len(x)<=140 for x in value):
        return frozenset()
    return frozenset(value)

def enabled(account=None):
    # Explicit, account-scoped customer-context gate. The production media
    # launcher cannot enable its pilot in this release.
    if not ready() or not executor.pilot_enabled() or frappe.conf.get("onechat_mobile_provider_customer_pilot") is not True:return False
    approved=approved_accounts(frappe.conf.get("onechat_mobile_provider_customer_accounts"))
    return bool(approved) and (account is None or account in approved)

def destination_digest(account,phone,number):
    # Scope the identifier. The digest is not a credential or a grant.
    return digest("mobile-destination:v1",account,phone,contract.destination(number))

def provider_key(account,phone,call_id):
    return digest("mobile-provider:v1",account,phone,call_id)

def save(doc):
    doc.save(ignore_permissions=True)

def deadline(doc,seconds):
    doc.deadline=add_to_date(now_datetime(),seconds=seconds)

def expired(doc):
    return not doc.deadline or get_datetime(doc.deadline)<=now_datetime()

def scope(doc,state):
    if getattr(doc,"move_json",None):
        from onechat.calling.mobile_move import scope as move_scope
        return move_scope(doc,state)
    if not enabled(doc.account):store.deny()
    parent=store.scope(doc.name,doc.agent,doc.account,doc.endpoint_revision,doc.policy_revision)
    value,_=readiness.scope(doc.agent,doc.account,doc.endpoint_revision)
    if not value or value[4]!=doc.policy_revision:store.deny()
    endpoint,account,number,_,_=value
    if str(account.phone_id)!=doc.phone_id or str(parent.phone_id)!=doc.phone_id or str(parent.peer)==number:
        store.deny()
    # Also reject self calling where a matched contact exposes the full
    # number even when the provider parent peer is opaque.
    if parent.contact and frappe.db.get_value("OneChat Contact",parent.contact,"wa_number")==number:store.deny()
    return account,number

def matches(leg,doc,state):
    return (leg.parent_call==doc.name and leg.agent==doc.agent and leg.account==doc.account and leg.phone_id==doc.phone_id
        and leg.epoch==state.epoch and leg.name==state.whatsapp and leg.endpoint_revision==doc.endpoint_revision
        and leg.policy_revision==doc.policy_revision)

def lock(candidate):
    if not ready() or not race.key(candidate):return None
    # Discover the immutable parent/agent, then lock in shared order.
    locator=frappe.db.get_value(DOCTYPE,candidate,["parent_call","agent","status","terminate_confirmed"],as_dict=True)
    if not locator:return None
    if locator.status=="Closed" and locator.terminate_confirmed and frappe.db.get_value(store.DOCTYPE,locator.parent_call,"agent")!=locator.agent:return None
    doc,state,rows=store.locked(locator.parent_call,locator.agent)
    leg=frappe.get_doc(DOCTYPE,candidate,for_update=True)
    if not matches(leg,doc,state):
        if leg.status=="Closed" and leg.terminate_confirmed:return None
        store.deny()
    return leg,doc,state

def outbound_collision(candidate,account=None,call_id=None):
    from onechat.calling import outbound_attempts as out
    if not out.ready():return False
    if frappe.db.exists(out.DOCTYPE,candidate):return True
    return bool(account and call_id and frappe.db.exists(out.DOCTYPE,{"provider_key":out.key_for(account,call_id)}))

def reserve(parent,agent,epoch):
    """Create a private provider leg from the exact existing race only."""
    if not enabled():store.deny()
    doc,state,rows=store.locked(parent,agent)
    if epoch!=state.epoch or state.phase!="offering" or "whatsapp" in state.declined or rows or int(time.time())>=state.expires:store.deny()
    account,number=scope(doc,state)
    old=lock(state.whatsapp)
    identity=destination_digest(doc.account,doc.phone_id,number)
    if old:
        leg,_,_=old
        if leg.status!="Reserved" or leg.destination_digest!=identity or leg.business_id!=str(account.business_id):store.deny()
        return leg.name
    if outbound_collision(state.whatsapp) or frappe.db.exists(DOCTYPE,{"parent_call":parent}):store.deny()
    leg=frappe.get_doc(dict(doctype=DOCTYPE,candidate=state.whatsapp,parent_call=parent,agent=agent,account=doc.account,
        phone_id=doc.phone_id,business_id=str(account.business_id),epoch=epoch,endpoint_revision=doc.endpoint_revision,
        policy_revision=doc.policy_revision,destination_digest=identity,status="Reserved"))
    deadline(leg,max(1,state.expires-int(time.time())))
    leg.insert(ignore_permissions=True)
    return leg.name

def identity(leg,doc,state):
    account,number=scope(doc,state)
    if (str(account.business_id)!=leg.business_id or not hmac.compare_digest(leg.destination_digest,destination_digest(doc.account,doc.phone_id,number))):
        store.deny()
    return account,number

def close_intent(leg,stage):
    leg.failure_stage=stage
    if leg.status in ("Reserved","Preparing"):
        leg.status="Closed";leg.terminate_confirmed=1
    elif leg.status!="Closed":leg.status="Ending";deadline(leg,60)
    save(leg)

def bind_provider(leg,call_id):
    from onechat.calling.signaling import checked_id
    try:call_id=checked_id(call_id)
    except SignalError:return False
    if leg.provider_id and leg.provider_id!=call_id:return False
    key=provider_key(leg.account,leg.phone_id,call_id)
    other=frappe.db.get_value(DOCTYPE,{"provider_key":key},"name")
    if (other and other!=leg.name) or outbound_collision(leg.name,leg.account,call_id):return False
    leg.provider_id=call_id;leg.provider_key=key
    return True

def dispatchable(doc,state,leg):
    if getattr(doc,"move_json",None):
        from onechat.calling.mobile_move import dispatchable as move_dispatchable
        return move_dispatchable(doc,state,leg)
    return (state.phase=="offering" and "whatsapp" not in state.declined and not expired(leg)
        and store.schedule_for(doc,state).mobile_allowed(state,int(time.time())) and enabled(doc.account))

def abandon_preparation(candidate,reason):
    frappe.db.rollback()
    loaded=lock(candidate)
    if not loaded:return "missing"
    leg,_,_=loaded
    if leg.status=="Preparing":close_intent(leg,reason)
    return leg.status

def dispatch(candidate):
    """One-shot connect, with provider GET and ICE gathering outside locks.

    Preparing is a committed, pre-provider claim. No connect can occur
    until it is revalidated as Dispatching. Browser selection can progress
    independently during slow upstream calls. A stale preparation may
    never bind a new media epoch or send a provider request.
    """
    if not enabled() or not executor.available():return "disabled"
    loaded=lock(candidate)
    if not loaded:return "missing"
    leg,doc,state=loaded
    if leg.status!="Reserved":return leg.status
    if not dispatchable(doc,state,leg):return "Deferred"
    try:account,number=identity(leg,doc,state)
    except Exception:
        close_intent(leg,"preflight");return leg.status
    leg.status="Preparing";save(leg)
    frappe.db.commit()
    try:
        if readiness.provider_check(account,number).get("can_call") is not True:
            return abandon_preparation(candidate,"permission")
        frappe.db.rollback()
        loaded=lock(candidate)
        if not loaded:return "missing"
        leg,doc,state=loaded
        if leg.status!="Preparing":return leg.status
        if not dispatchable(doc,state,leg):
            close_intent(leg,"offer_expired");return leg.status
        account,current=identity(leg,doc,state)
        if current!=number:store.deny()
        # Bind while the exact live parent is locked. Close cannot race
        # a late bind after signed absence has been acknowledged.
        moving=bool(getattr(doc,"move_json",None))
        if moving:
            from onechat.calling import mobile_move
            bound=mobile_move.bind(doc,state)
        else:bound=media.bind(frappe.local.site,leg.phone_id,doc.name,state)
        if bound.get("ok") is not True:raise SignalError("Binding failed")
        frappe.db.commit()
        offer=(mobile_move.negotiate(doc,state) if moving else media.negotiate(frappe.local.site,leg.phone_id,doc.name,state,"whatsapp")).get("sdp")
        payload=contract.connect_payload(number,offer,leg.name)
        if readiness.provider_check(account,number).get("can_call") is not True:
            return abandon_preparation(candidate,"permission")
        frappe.db.rollback()
        loaded=lock(candidate)
        if not loaded:return "missing"
        leg,doc,state=loaded
        if leg.status!="Preparing":return leg.status
        account,current=identity(leg,doc,state)
        if current!=number or not dispatchable(doc,state,leg):
            close_intent(leg,"scope_changed");return leg.status
    except Exception:
        return abandon_preparation(candidate,"preflight")
    leg.status="Dispatching";deadline(leg,90);save(leg)
    # Irreversible provider send must not be repeated after process crash,
    # timeout, malformed response or an early callback.
    frappe.db.commit()
    try:
        from onechat.whatsapp.accounts import graph
        pid=contract.response_id(graph(account,leg.phone_id+"/calls",method="POST",payload=payload))
    except Exception:
        loaded=lock(candidate)
        if loaded:
            leg,_,_=loaded
            if leg.status=="Dispatching" and not leg.provider_id:
                leg.status="Unknown";leg.failure_stage="provider_unknown";deadline(leg,120);save(leg)
        return leg.status if loaded else "Unknown"
    loaded=lock(candidate)
    if not loaded:return "Unknown"
    leg,doc,state=loaded
    if not bind_provider(leg,pid):
        close_intent(leg,"provider_identity_conflict");return leg.status
    if leg.status=="Dispatching":
        if int(time.time())>=state.expires or (state.phase!="offering" and not getattr(doc,"move_json",None)):close_intent(leg,"offer_expired");return leg.status
        leg.status="Dialing"
    save(leg)
    return leg.status

def route(account,phone,event,*,business_id=None):
    """Only after the exact account webhook signature is verified.

    Return True when the event belongs to a private candidate (even if
    rejected). Unknown events are not claimed by destination alone.
    """
    if not ready():return False
    known=frappe.db.get_value(DOCTYPE,{"provider_key":provider_key(account,phone,event.call_id)},"name")
    named=event.correlation if race.key(event.correlation) and frappe.db.exists(DOCTYPE,event.correlation) else None
    if not known and not named:return False
    if known and event.correlation and known!=event.correlation:return True
    # Historical terminal identities consume late callbacks, without
    # touching the current parent epoch or claiming a different leg.
    if frappe.db.exists(DOCTYPE,{"name":known or named,"status":"Closed","terminate_confirmed":1}):return True
    loaded=lock(known or named)
    if not loaded:return True
    leg,doc,state=loaded
    if leg.account!=account or leg.phone_id!=phone or leg.business_id!=business_id or leg.status in ("Reserved","Preparing") or (leg.status=="Closed" and not leg.provider_id):return True
    if event.destination:
        try:match=hmac.compare_digest(leg.destination_digest,destination_digest(account,phone,event.destination))
        except SignalError:return True
        if not match:return True
    elif not known:return True
    if not bind_provider(leg,event.call_id):return True
    if event.kind in ("ended","failed","rejected"):
        leg.terminate_confirmed=1;leg.status="Closed";save(leg)
        if state.phase in ("selected","active") and state.selected=="whatsapp" and not getattr(doc,"return_json",None):
            store.stage(doc.name,doc.agent,state.epoch,state.revision,"close")
        from onechat.calling.mobile_runtime import wake
        wake(doc.name)
        return True
    if getattr(doc,"move_json",None):
        from onechat.calling.mobile_move import route_candidate
        return route_candidate(leg,doc,state,event)
    if leg.status in CLEANUP:save(leg);return True
    # Late duplicate status callbacks after selection are not a new
    # candidate and must not terminate an already chosen mobile leg.
    if state.phase in ("selected","active"):
        if state.selected!="whatsapp" or not enabled(doc.account):close_intent(leg,"other_endpoint_selected")
        else:save(leg)
        return True
    if not enabled(doc.account) or expired(leg) or state.phase!="offering" or int(time.time())>=state.expires:
        close_intent(leg,"late_callback");return True
    try:identity(leg,doc,state)
    except Exception:close_intent(leg,"scope_changed");return True
    if event.kind=="answer":
        try:
            result=media.negotiate(frappe.local.site,phone,doc.name,state,"whatsapp",event.sdp)
            if result.get("ok") is not True:raise SignalError("Answer failed")
        except Exception:close_intent(leg,"answer_failed");return True
        leg.answer_applied=1;leg.status="Connecting"
    elif event.kind=="accepted":leg.accepted=1;leg.status="Connecting"
    elif event.kind=="ringing" and leg.status in ("Dispatching","Dialing"):leg.status="Ringing"
    save(leg)
    return True

def candidate_ready(candidate):
    """Separate Meta acceptance from actual signed connected media proof."""
    if not enabled():return False
    loaded=lock(candidate)
    if not loaded:return False
    leg,doc,state=loaded
    if leg.status!="Connecting" or not leg.accepted or not leg.answer_applied or not leg.provider_id or expired(leg) or state.phase!="offering" or int(time.time())>=state.expires:return False
    try:
        identity(leg,doc,state)
        st=media.status(frappe.local.site,leg.phone_id,doc.name,state.epoch)
        return (st.get("epoch")==state.epoch and type(st.get("revision")) is int and st["revision"]==0 and st.get("closing") is False
            and st.get("active")=="" and st.get("caller")=="connected" and st.get("whatsapp")=="connected" and st.get("answered") is True)
    except Exception:return False

def cleanup(candidate):
    """Trusted explicit cleanup; never resend connect. Exact original mapping.

    A known provider ID requires explicit termination confirmation. An
    unknown dispatch remains unresolved until a matching signed event.
    """
    loaded=lock(candidate)
    if not loaded:return "missing"
    leg,doc,state=loaded
    if leg.status=="Closed":return leg.status
    if state is not None and state.phase in ("selected","active") and state.selected=="whatsapp":
        store.stage(doc.name,doc.agent,state.epoch,state.revision,"close")
        close_intent(leg,"cancelled")
        return leg.status
    # Once a handset won, do not report completed cleanup ahead of
    # the durable media close journal. Its caller must drain that journal.
    if state is not None and state.phase=="closing" and leg.status not in ("Reserved","Closed"):
        return leg.status
    if leg.status in ("Reserved","Preparing"):close_intent(leg,"cancelled");return leg.status
    if leg.status=="Closed":return leg.status
    if leg.status not in CLEANUP:
        close_intent(leg,"cancelled")
    if not leg.provider_id:return leg.status
    # Cleanup deliberately does not require current consent, but never uses
    # a remapped account or arbitrary URL/phone. Only confirmed old leg.
    account=frappe.get_doc("OneChat Account",leg.account)
    if str(account.phone_id)!=leg.phone_id or str(account.business_id)!=leg.business_id or account.channel!="WhatsApp" or str(account.url).rstrip("/")!="https://graph.facebook.com" or not VERSION.fullmatch(str(account.version)):
        return leg.status
    if getattr(leg,"provider_key",None)!=provider_key(leg.account,leg.phone_id,leg.provider_id):return leg.status
    if leg.terminate_confirmed:
        leg.status="Closed";save(leg);return leg.status
    try:
        from onechat.calling.meta import send
        if send(account,leg.provider_id,"terminate") is True:
            leg.terminate_confirmed=1;leg.status="Closed";save(leg)
    except Exception:pass
    return leg.status

def activation_authorizer(doc,state,head):
    """For the trusted executor, never a browser-supplied grant.

    System activation does not require a handset connection, but the race
    remains subject to the exact scope and approved customer context.
    Mobile activation requires accepted and negotiated provider leg, live
    permission, and the still-connected chosen endpoint under the same lock.
    """
    if not enabled() or state.phase!="selected" or head.get("op")!="activate" or head.get("endpoint")!=state.selected:
        return False
    try:
        account,number=scope(doc,state)
        st=media.status(frappe.local.site,doc.phone_id,doc.name,state.epoch)
        if st.get("epoch")!=state.epoch or st.get("revision")!=state.revision or st.get("closing") is not False or st.get("caller")!="connected":return False
        other="system" if state.selected=="whatsapp" else "whatsapp"
        if st.get("isolated")!=other or st.get(other)!="absent" or st.get(state.selected)!="connected" or st.get("active") not in ("",state.selected):return False
        if state.selected=="system":return bool(doc.browser_digest and st.get("system_answered") is True)
        loaded=lock(state.whatsapp)
        if not loaded:return False
        leg,_,_=loaded
        if leg.status!="Connecting" or not leg.accepted or not leg.answer_applied or not leg.provider_id or expired(leg) or st.get("answered") is not True:return False
        if readiness.provider_check(account,number).get("can_call") is not True:return False
        identity(leg,doc,state)
        return int(time.time())<state.expires and enabled(doc.account)
    except Exception:return False

def reconcile(candidate):
    """One bounded reconciliation step, for a future dedicated worker.

    No scheduler is installed. Returns a private state; does not dial,
    select, activate, auto-resume or release unresolved provider ownership.
    """
    loaded=lock(candidate)
    if not loaded:return "missing"
    leg,doc,state=loaded
    if leg.status=="Closed":return "Closed"
    if leg.status in ("Ending","Unknown"):return cleanup(candidate)
    # A crash after the dispatch claim cannot be distinguished from a
    # provider acceptance. Keep it unresolved, never return to Reserved.
    if leg.status=="Dispatching" and expired(leg) and not leg.provider_id:
        leg.status="Unknown";leg.failure_stage="provider_unknown";deadline(leg,120);save(leg)
        return leg.status
    if state.phase in ("closing","closed") or (state.phase in ("selected","active") and state.selected!="whatsapp") or (state.phase!="active" and expired(leg)) or (state.phase=="offering" and int(time.time())>=state.expires):
        return cleanup(candidate)
    if not enabled(doc.account):return cleanup(candidate)
    return leg.status

def select_ready(candidate):
    """Select a handset only on persisted signed-provider and media proof.

    This trusted internal operation stages the winner; it does not activate
    media. The transaction owner must commit before running journal effects.
    """
    if not enabled():return False
    loaded=lock(candidate)
    if not loaded:return False
    leg,doc,state=loaded
    if not candidate_ready(candidate):return False
    try:
        account,number=identity(leg,doc,state)
        if readiness.provider_check(account,number).get("can_call") is not True:return False
        identity(leg,doc,state)
        if not candidate_ready(candidate) or not enabled(doc.account):return False
        selected,rows=store.stage(doc.name,doc.agent,state.epoch,state.revision,"select","whatsapp",candidate,
            authenticated=True,media_ready=True,authorized=True)
        return selected.phase=="selected" and selected.selected=="whatsapp" and bool(rows)
    except Exception:return False

def execute_journal(parent,agent,epoch,revision,*,publish_parent=False):
    """Internal one-head worker entry. Caller owns commit and next scheduling."""
    if not enabled():return {"status":"disabled"}
    return executor.execute_head(parent,agent,epoch,revision,authorize=activation_authorizer,publish_parent=publish_parent)
