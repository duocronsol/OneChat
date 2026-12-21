"""Site-wide administrator intent, distinct from actual transport activation."""
import json
import frappe
from frappe import _
from frappe.utils import now_datetime
from onechat.calling.mobile_endpoint_policy import MODES,Policy,resolve
from onechat.collaboration import endpoint_registry as endpoints
from onechat.workspace.session import require_admin,require_app_user

DOCTYPE="OneChat Communication Policy"
NAME="global"
DEFAULT={"mirror_requested":False,"mirror_accounts":[],"daily_limit":100,
         "handoff_requested":False,"default_mode":"system_only","allow_override":False,
         "allow_manual":False,"fallback_seconds":15,"allow_system_fallback":True}
FLAGS=("mirror_requested","handoff_requested","allow_override","allow_manual","allow_system_fallback")

def ready():return frappe.db.table_exists(DOCTYPE)

def normalize(value):
    if not isinstance(value,dict) or set(value)!=set(DEFAULT):raise ValueError("Invalid policy fields.")
    out=dict(value)
    for f in FLAGS:
        if type(out[f]) is not bool:raise ValueError("Invalid policy flag.")
    if not isinstance(out["default_mode"],str) or out["default_mode"] not in MODES:raise ValueError("Invalid calling mode.")
    for key,low,high in (("daily_limit",1,10000),("fallback_seconds",5,30)):
        if type(out[key]) is not int or not low<=out[key]<=high:raise ValueError("Invalid policy limit.")
    accounts=out["mirror_accounts"]
    if not isinstance(accounts,list) or len(accounts)>50 or any(not isinstance(a,str) or not a or len(a)>140 for a in accounts):raise ValueError("Invalid account list.")
    out["mirror_accounts"]=sorted(set(accounts))
    if out["mirror_requested"] and not accounts:raise ValueError("Select at least one business account.")
    return out

def read(*,lock=False):
    if not ready():return dict(DEFAULT),0
    row=frappe.db.get_value(DOCTYPE,NAME,["policy_json","revision"],as_dict=True,for_update=lock)
    if not row:return dict(DEFAULT),0
    try:return normalize(json.loads(row.policy_json)),int(row.revision)
    except (ValueError,TypeError,KeyError):return dict(DEFAULT),int(row.revision or 0)

def account_options(user):
    return [r.name for r in frappe.get_all(endpoints.ACCOUNT,filters={"status":"Active","channel":"WhatsApp"},fields=["name"],order_by="name",limit_page_length=0) if endpoints.allowed_account(r.name,user)]

def projection():
    value,rev=read()
    # Only reveal accounts the administrator is allowed to use.
    accounts=account_options(frappe.session.user)
    value["mirror_accounts"]=[a for a in value["mirror_accounts"] if a in accounts]
    from onechat.collaboration import mirror_release
    active=bool(value["mirror_requested"] and any(mirror_release.activation(a,rev) for a in value["mirror_accounts"]))
    return {"policy":value,"revision":rev,"accounts":accounts,"mirror_active":active,"handoff_active":False}

@frappe.whitelist(methods=["POST"])
def get():
    require_admin()
    return projection()

@frappe.whitelist(methods=["POST"])
def save(policy,expected_revision):
    require_admin()
    if not ready():frappe.throw(_("Communication policy is not installed."))
    try:
        value=normalize(json.loads(policy) if isinstance(policy,str) else policy)
        expected=endpoints.revision(expected_revision)
    except (ValueError,TypeError) as err:frappe.throw(_(str(err)))
    if any(a not in account_options(frappe.session.user) for a in value["mirror_accounts"]):frappe.throw(_("Business account unavailable."),frappe.PermissionError)
    # Stable singleton lock even before first policy row exists.
    frappe.db.sql("select name from tabUser where name='Administrator' for update")
    row=frappe.get_doc(DOCTYPE,NAME,for_update=True) if frappe.db.exists(DOCTYPE,NAME) else None
    if (int(row.revision or 0) if row else 0)!=expected:frappe.throw(_("Policy changed. Refresh and try again."))
    if row:
        try:old=normalize(json.loads(row.policy_json))
        except (ValueError,TypeError):frappe.throw(_("Stored policy needs administrator repair."))
        # An admin with restricted account visibility cannot overwrite
        # a global policy containing accounts outside their scope.
        if any(a not in account_options(frappe.session.user) for a in old["mirror_accounts"]):frappe.throw(_("Full policy account access is required."),frappe.PermissionError)
    else:row=frappe.get_doc(dict(doctype=DOCTYPE,policy_key=NAME))
    row.update(dict(policy_json=json.dumps(value,sort_keys=True),revision=expected+1,requested_at=now_datetime()))
    row.save(ignore_permissions=True)
    return projection()

def requested_mode(value,profile):
    return resolve(Policy(enabled=value["handoff_requested"],default=value["default_mode"],allow_override=value["allow_override"],allow_manual=value["allow_manual"],fallback_seconds=value["fallback_seconds"],allow_system_fallback=value["allow_system_fallback"]),profile)

def agent_readiness(profile,verified,call_requested,account=None,user=None):
    value,_=read()
    result=dict(requested_mode=requested_mode(value,profile),effective_mode="system_only",
        policy_requested=value["handoff_requested"],ownership_verified=bool(verified),
        calling_requested=bool(call_requested),provider_permission_confirmed=False,bridge_ready=False)
    if account and user and verified and call_requested:
        from onechat.calling import mobile_readiness
        scope,reason=mobile_readiness.scope(user,account)
        if scope:
            observed=mobile_readiness.snapshot(scope)
            result.update({k:v for k,v in observed.items() if k!="permission"})
            result["provider_permission_confirmed"]=bool(observed.get("permission") and observed["permission"].get("can_call") is True)
            result["permission"]=observed.get("permission")
        else:result["reason"]=reason
    return result
