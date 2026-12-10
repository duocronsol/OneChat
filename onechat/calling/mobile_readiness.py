"""Private agent endpoint permission qualification, never a call authorization.

Only the endpoint owner can perform a live Meta GET. No contact creation,
messages, call requests, provider writes or routing changes. Cached results
are short-lived UI observations bound to endpoint and policy revision.
"""
import time
import re
import secrets
import frappe
from frappe import _
from onechat.collaboration import endpoint_registry as e, communication_policy as policy
from onechat.collaboration.keys import digest
from onechat.calling import outbound_contract as contract

TTL=60
STATES=("temporary","permanent","no_permission","unavailable")
REASONS=("provider_restricted","calling_disabled","quality_restricted","account_ineligible","provider_throttled","provider_error")
LIMIT=100

def unavailable(reason):
    return {"status":"unavailable","can_call":False,"can_request":False,"reason":reason}

def binding(row,account,rev):
    return digest("onechat:mobile-readiness:v1",row.name,int(row.revision),row.agent,
        account.name,str(account.phone_id),str(account.business_id),row.sender,rev)

def epoch_key(user,account):
    return "onechat:mobile-permission-epoch:"+digest("agent-account",user,account)

def epoch(user,account):
    return frappe.cache().get_value(epoch_key(user,account),use_local_cache=False) or ""

def observed_key(value):
    row,account,_,_,rev=value
    return cache_key(digest("mobile-observation",binding(row,account,rev),epoch(row.agent,account.name)))

def cache_key(value):
    return "onechat:mobile-permission:"+value

def scope(user,account,expected=None):
    """Exact self-owned verified endpoint and provider mapping."""
    provider=e.allowed_account(account,user)
    if not provider or not e.registered(user,account):
        return None,"account_unavailable"
    row=frappe.db.get_value(e.DOCTYPE,e.key(user,account),
        ["name","agent","account","revision","state","sender","phone_id","proof_business_id","verified_at","call_requested","call_preference"],as_dict=True)
    if not row or row.agent!=user or row.account!=account or row.state!="Verified" or not row.verified_at:
        return None,"ownership_required"
    if str(row.phone_id)!=str(provider.phone_id) or not provider.business_id or str(row.proof_business_id)!=str(provider.business_id):
        return None,"ownership_required"
    if expected is not None and int(row.revision)!=expected:
        return None,"registration_changed"
    if not row.call_requested:
        return None,"consent_required"
    try:
        number=e.normalize(row.sender)[1:]
        if number=="".join(c for c in str(provider.display_phone_number or "") if c.isdecimal()):
            return None,"ownership_required"
    except ValueError:return None,"ownership_required"
    from onechat.calling.outbound_attempts import enabled
    if not enabled(account):return None,"outbound_disabled"
    doc=frappe.get_doc(e.ACCOUNT,account)
    if (doc.channel!="WhatsApp" or doc.status!="Active" or not str(doc.phone_id).isdecimal()
        or str(doc.url).rstrip("/")!="https://graph.facebook.com"
        or not re.fullmatch(r"v[0-9]{1,3}\.[0-9]{1,2}",str(doc.version))
        or str(doc.phone_id)!=str(provider.phone_id) or str(doc.business_id)!=str(provider.business_id)):
        return None,"account_unavailable"
    value,rev=policy.read()
    return (row,doc,number,value,rev),None

def sanitized(raw,now):
    value=contract.permission(raw,now)
    result={k:value[k] for k in ("status","can_call","can_request")}
    if result["status"]=="temporary":
        permission=raw["permission"]
        result["permission_expires"]=permission.get("expiration_time",permission.get("expiration"))
    return result

def provider_check(account,number):
    from onechat.whatsapp.accounts import graph
    try:
        response=graph(account,str(account.phone_id)+"/call_permissions",params={"user_wa_id":number},method="GET")
        return sanitized(response,int(time.time()))
    except Exception as exc:
        code=getattr(exc,"code",None)
        reason={138013:"provider_restricted",138000:"calling_disabled",138014:"quality_restricted",
            138015:"account_ineligible",613:"provider_throttled"}.get(code,"provider_error") if type(code) is int else "provider_error"
        return unavailable(reason)

def observation(data,now):
    """Only bounded known fields. Never return an arbitrary provider value."""
    if not isinstance(data,dict):return None
    status=data.get("status");checked=data.get("checked_at")
    if not isinstance(status,str) or status not in STATES or type(checked) is not int or not 0<=now-checked<TTL:return None
    valid_until=checked+TTL
    if status=="temporary":
        expires=data.get("permission_expires")
        if type(expires) is not int or expires<=now:return None
        valid_until=min(valid_until,expires)
    out={"status":status,"checked_at":checked,"valid_until":valid_until,
         "can_call":status in ("temporary","permanent") and data.get("can_call") is True,
         "can_request":data.get("can_request") is True}
    if status=="temporary":out["permission_expires"]=data["permission_expires"]
    if isinstance(data.get("reason"),str) and data.get("reason") in REASONS:out["reason"]=data["reason"]
    return out

def local_readiness(account):
    """Read-only local prerequisites, never provider permission or live UAT.
    Explicit account context approval and rollback flags are not bypassed.
    """
    from onechat.calling import mobile_runtime as runtime, mobile_provider as provider
    from onechat.calling import mobile_executor as executor, mobile_route_policy as routing, mobile_return, mobile_move
    from onechat.calling.outbound_attempts import enabled as outbound_enabled
    state={"schema":False,"account_approved":False,"workers_ready":False,
        "runtime_configured":False,"media_capability":False,"bridge_ready":False,
        "whatsapp_only_ready":False,"manual_move_ready":False}
    try:
        state["schema"]=bool(provider.ready())
        state["account_approved"]=bool(provider.enabled(account))
        state["workers_ready"]=bool(runtime.queue_ready())
        state["runtime_configured"]=bool(runtime.configured())
        if state["schema"]:
            state["media_capability"]=bool(executor.available())
        state["bridge_ready"]=bool(outbound_enabled(account) and all(state[k] for k in
            ("schema","account_approved","workers_ready","runtime_configured","media_capability")))
        if state["bridge_ready"]:
            state["whatsapp_only_ready"]=bool(routing.enabled(account))
            state["manual_move_ready"]=bool(mobile_move.enabled(account) and mobile_return.enabled(account) and mobile_return.available())
    except Exception:
        # A failed readiness probe is not permission to call.
        state.update(bridge_ready=False,whatsapp_only_ready=False,manual_move_ready=False)
    return state


def effective_readiness(requested, observed, local):
    permitted=bool(observed and observed.get("can_call") is True)
    bridge=local.get("bridge_ready") is True
    allowed=bridge and permitted
    if not local.get("schema"):reason="mobile_schema_missing"
    elif not local.get("account_approved"):reason="mobile_account_not_approved"
    elif not local.get("workers_ready"):reason="mobile_workers_unavailable"
    elif not local.get("runtime_configured"):reason="mobile_runtime_disabled"
    elif not local.get("media_capability") or not bridge:reason="mobile_media_unavailable"
    elif not permitted:reason="mobile_permission_required"
    elif requested=="whatsapp_only" and not local.get("whatsapp_only_ready"):reason="mobile_strict_not_enabled"
    elif requested=="system_only":reason="mobile_system_preference"
    else:reason="ready"
    mode=requested if allowed and (requested!="whatsapp_only" or local.get("whatsapp_only_ready") is True) else "system_only"
    return {"bridge_ready":bridge,"activation_available":allowed,
        "effective_mode":mode,"reason":reason,"local_readiness":local,
        "manual_move_ready":bool(allowed and local.get("manual_move_ready") is True)}


def snapshot(scope_value,local=None):
    row,account,_,value,rev=scope_value
    now=int(time.time())
    try:result=observation(frappe.cache().get_value(observed_key(scope_value),use_local_cache=False),now)
    except Exception:result=None
    requested=policy.requested_mode(value,row.call_preference or "inherit")
    return {"permission":result,"permission_checked":bool(result),
        "requested_mode":requested,"policy_requested":bool(value["handoff_requested"]),
        **effective_readiness(requested,result,local if local is not None else local_readiness(account.name))}


def blocked(reason):
    return {"permission":None,"permission_checked":False,"bridge_ready":False,
        "effective_mode":"system_only","activation_available":False,"reason":reason}

@frappe.whitelist(methods=["POST"])
def status(account):
    user=e.actor()
    value,reason=scope(user,account)
    return snapshot(value) if value else blocked(reason)

@frappe.whitelist(methods=["POST"])
def check(account,expected_revision):
    user=e.actor()
    try:expected=e.revision(expected_revision)
    except ValueError:return blocked("registration_changed")
    value,reason=scope(user,account,expected)
    if not value:return blocked(reason)
    row,doc,number,_,rev=value
    before=binding(row,doc,rev)
    try:before_key=observed_key(value)
    except Exception:return blocked("unavailable")
    # Per endpoint and per owner throttle; never accept a destination from
    # the client. Retain throttle on network failure.
    cache=frappe.cache()
    try:
        if not cache.set(cache.make_key("onechat:mobile-check:"+digest("agent",user)),"1",ex=5,nx=True):
            return {**snapshot(value),"reason":"throttled"}
    except Exception:return blocked("unavailable")
    result=provider_check(doc,number)
    # This RPC is read-only in SQL. End the read transaction so a concurrent
    # revoke, account remap or policy revision cannot reuse an old snapshot.
    frappe.db.rollback()
    current,reason=scope(user,account,expected)
    if not current:return blocked(reason)
    if binding(current[0],current[1],current[4])!=before:return blocked("registration_changed")
    try:
        if observed_key(current)!=before_key:return blocked("permission_changed")
    except Exception:return blocked("unavailable")
    checked=int(time.time())
    clean=observation({**result,"checked_at":checked},checked)
    if clean is None:return blocked("unavailable")
    try:cache.set_value(before_key,clean,expires_in_sec=max(1,clean["valid_until"]-checked))
    except Exception:return blocked("unavailable")
    return snapshot(current)

def invalidate_reply(account,number):
    """Trusted caller has already authenticated the account webhook.
    Rotate an opaque epoch so an in-flight GET cannot resurrect old evidence.
    No grant is created from a webhook.
    """
    if not frappe.db.table_exists(e.DOCTYPE):return False
    rows=frappe.get_all(e.DOCTYPE,filters={"account":account.name,"sender":"+"+number,
        "state":"Verified","phone_id":str(account.phone_id),"proof_business_id":str(account.business_id)},fields=["agent"],limit_page_length=2)
    if len(rows)!=1:return False
    user=rows[0].agent
    value,_=scope(user,account.name)
    if not value or value[2]!=number:return False
    frappe.cache().set_value(epoch_key(user,account.name),secrets.token_hex(16),expires_in_sec=180)
    frappe.publish_realtime("onechat_mobile_permission_changed",{},user=user,after_commit=True)
    return True

@frappe.whitelist(methods=["POST"])
def admin_summary(account):
    """Bounded aggregate counts, no number, identity, cache key or provider I/O."""
    from onechat.workspace.session import require_admin
    require_admin()
    if not frappe.db.table_exists(e.DOCTYPE) or not e.allowed_account(account,frappe.session.user):frappe.throw(_("Business account unavailable."),frappe.PermissionError)
    rows=frappe.get_all(e.DOCTYPE,filters={"account":account},fields=["agent"],limit_page_length=LIMIT+1,order_by="name")
    local=local_readiness(account)
    counts={"registered":0,"verified_opted_in":0,"permission_observed":0,"permission_allowed":0}
    for row in rows[:LIMIT]:
        counts["registered"]+=1
        value,_=scope(row.agent,account)
        if not value:continue
        counts["verified_opted_in"]+=1
        observed=snapshot(value,local)["permission"]
        if observed:
            counts["permission_observed"]+=1
            counts["permission_allowed"]+=int(observed["can_call"])
    return {"account":account,"counts":counts,"truncated":len(rows)>LIMIT,"bridge_ready":local["bridge_ready"],"activation_available":bool(local["bridge_ready"] and counts["permission_allowed"]),"local_readiness":local}
