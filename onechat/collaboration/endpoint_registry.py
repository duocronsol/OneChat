"""Private endpoint registry for UNI-06/TEL-29.

Only authenticated provider proof may mark an endpoint verified;
no registration authorizes delivery. Consent requests are separate from actual provider permissions.
All writes are self-service under a user lock and optimistic revision.
"""
import re
import frappe
from frappe import _
from onechat.collaboration.keys import digest
from onechat.calling.mobile_endpoint_policy import PROFILE_MODES
from onechat.calling.direct_agent import registered
from onechat.calling.reservations import lock_user
from onechat.inbox import accounts
from onechat.workspace.session import require_app_user
from onechat.workspace import numbers

DOCTYPE="OneChat Agent Endpoint"
PHONE=re.compile(r"\+[1-9][0-9]{6,14}\Z")
ACCOUNT="OneChat Account"


def normalize(number):
    if not isinstance(number,str) or not PHONE.fullmatch(number.strip()):
        raise ValueError("Use an international number such as +971501234567.")
    return number.strip()


def flag(value):
    if type(value) not in (int,bool,str) or str(value) not in ("0","1","True","False"):
        raise ValueError("Invalid consent request.")
    return str(value) in ("1","True")


def revision(value):
    if type(value) not in (int,str) or not re.fullmatch(r"[0-9]{1,10}",str(value)) or int(value)>2147483646:
        raise ValueError("Invalid revision.")
    return int(value)


def masked(number):
    return "•••• "+number[-4:] if number else ""


def actor():
    require_app_user()
    user=frappe.session.user
    if not registered(user) or not frappe.db.table_exists(DOCTYPE):
        frappe.throw(_("Endpoint registration is not available."),frappe.PermissionError)
    return user


def allowed_account(account,user):
    if not isinstance(account,str) or not account or len(account)>140:return None
    row=frappe.db.get_value(ACCOUNT,account,["name","status","channel","phone_id","business_id","display_phone_number"],as_dict=True)
    if not row or row.status!="Active" or row.channel!="WhatsApp" or not row.phone_id:
        return None
    if not accounts.can_use(account,user) or account in numbers.hidden(user):
        return None
    return row


def key(user,account):
    return digest("onechat:agent-endpoint:v1",user,account)


def project(row,account):
    if not row:return {"account":account,"state":"Not registered","revision":0,"verified":False,
                       "number":"","message_requested":False,"call_requested":False,"call_preference":"inherit"}
    return {"account":account,"state":row.state,"revision":int(row.revision or 0),
            "verified":row.state=="Verified","number":masked(row.sender),"message_requested":bool(row.message_requested),
            "call_requested":bool(row.call_requested),"call_preference":row.call_preference or "inherit"}


@frappe.whitelist(methods=["POST"])
def profile():
    user=actor()
    eligible=[r.name for r in frappe.get_all(ACCOUNT,filters={"status":"Active","channel":"WhatsApp"},fields=["name"],order_by="name",limit_page_length=0) if allowed_account(r.name,user)]
    # Also show revoked/inaccessible accounts already registered to allow
    # the owner to withdraw a request after an account is restricted.
    rows=frappe.get_all(DOCTYPE,filters={"agent":user},fields=["account","sender","state","revision","message_requested","call_requested","call_preference","phone_id","proof_business_id"],limit_page_length=0)
    by_account={r.account:r for r in rows}
    result=[]
    for a in sorted(set(eligible)|set(by_account)):
        row=by_account.get(a)
        provider=allowed_account(a,user) if a in eligible else None
        item=project(row,a)
        if item["verified"] and (not provider or row.phone_id!=provider.phone_id or row.proof_business_id!=provider.business_id):
            item.update(verified=False,state="Pending")
        from onechat.collaboration.communication_policy import agent_readiness
        item["calling_readiness"]=agent_readiness(item["call_preference"],item["verified"],item["call_requested"],a,user)
        result.append({**item,"account_available":bool(provider)})
    return {"rows":result,"delivery_enabled":False}


def locked(user,account,expected):
    lock_user(user)
    if not registered(user):frappe.throw(_("Endpoint registration is not available."),frappe.PermissionError)
    name=key(user,account)
    row=frappe.get_doc(DOCTYPE,name,for_update=True) if frappe.db.exists(DOCTYPE,name) else None
    if (int(row.revision or 0) if row else 0)!=expected:
        frappe.throw(_("Registration changed. Refresh and try again."))
    return row,name


@frappe.whitelist(methods=["POST"])
def request_registration(account,number,expected_revision=0,message_requested=0,call_requested=0,call_preference="inherit"):
    user=actor()
    if not isinstance(account,str) or not account or len(account)>140:frappe.throw(_("Invalid account."))
    try:
        sender=normalize(number);expected=revision(expected_revision)
        message=flag(message_requested);calling=flag(call_requested)
        if not isinstance(call_preference,str) or call_preference not in PROFILE_MODES:raise ValueError("Invalid calling preference.")
    except ValueError as e:frappe.throw(_(str(e)))
    row,name=locked(user,account,expected)
    provider=allowed_account(account,user)
    if not provider:frappe.throw(_("Business account is not available."),frappe.PermissionError)
    if not row:
        row=frappe.get_doc(dict(doctype=DOCTYPE,record_key=name,agent=user,account=account))
    row.update(proof_reset())
    row.update(dict(phone_id=provider.phone_id,sender=sender,state="Pending",revision=expected+1,
                    message_requested=int(message),call_requested=int(calling),call_preference=call_preference))
    row.save(ignore_permissions=True)
    return project(row,account)


@frappe.whitelist(methods=["POST"])
def revoke(account,expected_revision):
    user=actor()
    if not isinstance(account,str) or not account or len(account)>140:frappe.throw(_("Invalid account."))
    try:expected=revision(expected_revision)
    except ValueError as e:frappe.throw(_(str(e)))
    row,_name=locked(user,account,expected)
    if not row:return project(None,account)
    row.update(proof_reset())
    row.update(dict(sender="",state="Revoked",revision=expected+1,message_requested=0,call_requested=0,call_preference="inherit"))
    row.save(ignore_permissions=True)
    return project(row,account)


def proof_reset():
    return dict(challenge_lookup="",challenge_digest="",challenge_issued=0,
                challenge_expires=0,proof_business_id="",verified_at=None)

@frappe.whitelist(methods=["POST"])
def save_preferences(account,expected_revision,message_requested=0,call_requested=0,call_preference="inherit"):
    """Changing consent/preference keeps valid ownership proof, but advances
    the endpoint revision so previous DM consent cannot silently resume."""
    user=actor()
    if not isinstance(account,str) or not account or len(account)>140:frappe.throw(_("Invalid account."))
    try:
        expected=revision(expected_revision);message=flag(message_requested);calling=flag(call_requested)
        if not isinstance(call_preference,str) or call_preference not in PROFILE_MODES:raise ValueError("Invalid calling preference.")
    except ValueError as e:frappe.throw(_(str(e)))
    row,_=locked(user,account,expected)
    provider=allowed_account(account,user)
    if not row or row.state!="Verified" or not row.sender or not provider or row.phone_id!=provider.phone_id or row.proof_business_id!=provider.business_id:
        frappe.throw(_("Verify your WhatsApp number before changing preferences."))
    desired=dict(message_requested=int(message),call_requested=int(calling),call_preference=call_preference if calling else "inherit")
    if any(row.get(k)!=v for k,v in desired.items()):
        row.update(desired);row.revision=expected+1;row.save(ignore_permissions=True)
    result=project(row,account)
    from onechat.collaboration.communication_policy import agent_readiness
    result["calling_readiness"]=agent_readiness(result["call_preference"],True,result["call_requested"],account,user)
    return result
