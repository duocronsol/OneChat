"""Authenticated browser candidate; no client-supplied readiness authority."""
import time
import frappe
from onechat.calling import mobile_race_store as store,mobile_provider as provider,mobile_media as media,mobile_parent as parent
from onechat.calling import internal_signal_policy as device
from onechat.calling.signaling import SignalError

def failed_mobile(state):
    return bool(frappe.db.get_value(provider.DOCTYPE,state.whatsapp,"status")=="Closed")

def runtime_enabled(account):
    from onechat.calling.mobile_runtime import enabled
    return enabled(account)

def allowed(doc,state):
    return store.schedule_for(doc,state).browser_allowed(state,int(time.time()),mobile_failed=failed_mobile(state))

def view(row,user):
    if row.status!="Queued" or getattr(row,"queue_user",None)!=user or not runtime_enabled(row.account):return False
    if not frappe.db.exists(store.DOCTYPE,row.name):return False
    doc=frappe.get_doc(store.DOCTYPE,row.name)
    if doc.agent!=user or doc.account!=row.account or not runtime_enabled(doc.account):return False
    try:
        state=store.decode(doc.state_json)
        return not doc.browser_digest and allowed(doc,state)
    except (ValueError,SignalError):return False

def own(name,token,*,claim=False):
    from onechat.workspace.session import require_app_user
    require_app_user()
    try:proof=device.claim_digest(token)
    except ValueError:store.deny()
    user=frappe.session.user
    doc,state,rows=store.locked(name,user)
    if claim:
        if not runtime_enabled(doc.account) or not allowed(doc,state):store.deny()
        store.scope(name,user,doc.account,doc.endpoint_revision,doc.policy_revision)
        if not doc.browser_digest:
            doc.browser_digest=proof
            doc.save(ignore_permissions=True)
    if not device.matches(doc.browser_digest,token):store.deny()
    return doc,state,rows

@frappe.whitelist(methods=["POST"])
def reserve(name,device_token):
    doc,state,_=own(name,device_token,claim=True)
    return {"seconds":max(0,state.expires-int(time.time()))}

@frappe.whitelist(methods=["POST"])
def offer(name,device_token,sdp):
    doc,state,_=own(name,device_token)
    if not runtime_enabled(doc.account) or not allowed(doc,state):store.deny()
    store.scope(name,doc.agent,doc.account,doc.endpoint_revision,doc.policy_revision)
    try:device.validate_sdp(sdp)
    except ValueError:store.deny()
    if media.bind(frappe.local.site,doc.phone_id,name,state).get("ok") is not True:raise SignalError("Mobile media unavailable.")
    answer=media.negotiate(frappe.local.site,doc.phone_id,name,state,"system",sdp).get("sdp")
    if not isinstance(answer,str) or not answer.startswith("v=0"):raise SignalError("Mobile media unavailable.")
    return {"sdp":answer}

def select_ready(doc,state):
    if not doc.browser_digest or not runtime_enabled(doc.account) or not allowed(doc,state):return False
    try:
        store.scope(doc.name,doc.agent,doc.account,doc.endpoint_revision,doc.policy_revision)
        status=media.status(frappe.local.site,doc.phone_id,doc.name,state.epoch)
        if not (status.get("epoch")==state.epoch and status.get("revision")==0 and status.get("closing") is False
            and status.get("active")=="" and status.get("caller")=="connected" and status.get("system")=="connected" and status.get("system_answered") is True):
            return False
        selected,rows=store.stage(doc.name,doc.agent,state.epoch,state.revision,"select","system",state.system,
            authenticated=True,media_ready=True,authorized=True)
        return selected.phase=="selected" and selected.selected=="system" and bool(rows)
    except (SignalError,frappe.PermissionError,ValueError):return False

@frappe.whitelist(methods=["POST"])
def poll(name,device_token):
    doc,state,_=own(name,device_token)
    if state.phase=="closed":
        current=parent.exact_parent(doc)
        if current and current.status in ("Connected","Held") and current.agent==doc.agent and device.matches(current.agent_device_digest,device_token):
            from onechat.calling.agent import public
            return {"status":"connected","call":public(current)}
        return {"status":"lost"}
    if state.phase=="closing" or (state.selected and state.selected!="system") or "system" in state.declined:
        return {"status":"lost"}
    if state.phase=="offering":
        if int(time.time())>=state.expires:return {"status":"lost"}
        select_ready(doc,state)
    return {"status":"waiting"}

@frappe.whitelist(methods=["POST"])
def cancel(name,device_token):
    doc,state,_=own(name,device_token)
    if state.phase=="offering":
        store.stage(name,doc.agent,state.epoch,state.revision,"decline","system",state.system,authenticated=True)
    elif state.phase in ("selected","active") and state.selected=="system":
        store.stage(name,doc.agent,state.epoch,state.revision,"close")
    elif state.phase=="closed":
        current=parent.exact_parent(doc)
        if current and current.status in ("Connected","Held") and current.agent==doc.agent and device.matches(current.agent_device_digest,device_token):
            from onechat.calling.agent import command
            command(name,"hangup",device_token)
    from onechat.calling.mobile_runtime import wake
    wake(name)
    return {"ok":True}
