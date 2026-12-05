"""Dormant text-delivery worker, not registered with scheduler or RPC.
A fresh transaction is required for each step. A committed claim is never
automatically replayed after an uncertain provider outcome. The release
gate remains hard closed pending provider approval and concurrency UAT.
"""
import re
import frappe
from onechat.collaboration import mirror_transport as transport, mirror_delivery as ledger
from onechat.collaboration import mirror_window as windows, endpoint_registry as endpoints, threads as t, keys

def account_approved(account):
    # Explicit configuration is an additional restriction, never sufficient
    # to turn on the hard release gate.
    approved=frappe.conf.get("onechat_mirror_approved_accounts")
    from onechat.collaboration import communication_policy
    value,_=communication_policy.read()
    return isinstance(approved,list) and account in approved and value["mirror_requested"] and account in value["mirror_accounts"]

def prepare(doc,row):
    if not transport.enabled() or not t.enabled() or not account_approved(row.account):
        return None,"disabled"
    if not ledger.eligible(doc,row,ledger.event(doc,row.activity)):
        return None,"consent_changed"
    user=frappe.db.get_value(t.IDENTITY,row.recipient,"user")
    if not user:return None,"endpoint_unavailable"
    sender=frappe.db.get_value(endpoints.DOCTYPE,endpoints.key(user,row.account),"sender")
    if not isinstance(sender,str) or not endpoints.PHONE.fullmatch(sender):
        return None,"endpoint_unavailable"
    if not windows.open_window(row.account,sender[1:]):
        return None,"window_closed"
    account=frappe.get_doc(endpoints.ACCOUNT,row.account)
    if account.status!="Active" or account.channel!="WhatsApp" or str(account.url).rstrip("/")!="https://graph.facebook.com" or not re.fullmatch(r"v[0-9]{1,3}\.[0-9]{1,2}",str(account.version)) or not str(account.phone_id).isdecimal():
        return None,"account_unavailable"
    from onechat.collaboration import media
    if media.ready() and frappe.db.exists(media.ATTACHMENT,row.activity):
        return None,"unsupported_content"
    a=frappe.db.get_value(t.ACTIVITY,row.activity,["body","actor_identity"],as_dict=True)
    author=frappe.db.get_value(t.IDENTITY,a.actor_identity,"user")
    label=frappe.db.get_value("OneChat User",{"user":author},"full_name") or "Agent"
    # Use plain text and attribution; don't embed raw phone or user identifiers.
    label=" ".join(str(label).split())[:100]
    text="OneChat direct message · "+label+"\n"+keys.decode_body(a.body)
    if len(text)>4096:return None,"content_too_long"
    return (account,{"messaging_product":"whatsapp","recipient_type":"individual","to":sender[1:],"type":"text","text":{"body":text,"preview_url":False}}),""

def preflight(name):
    if not transport.enabled() or not ledger.ready():return "disabled"
    doc,row=ledger.locked(name)
    if not row or row.state!="Planned":return "not_planned"
    _,reason=prepare(doc,row)
    return reason or "ready"

def dispatch(name,*,reserve_quota=None):
    """Trusted worker only. Explicit quota reservation callback required.
    Never called by current production hooks. Provider errors are sanitized.
    A separate deployment gate must address revocation between final check
    and network I/O, and reconciliation of receipts before submit commits.
    """
    if not transport.enabled() or not ledger.ready():return "disabled"
    doc,row=ledger.locked(name)
    if not row or row.state!="Planned":return "not_planned"
    prepared,reason=prepare(doc,row)
    if reason:return reason
    if reserve_quota is None:
        from onechat.collaboration.mirror_quota import reserve as reserve_quota
    if reserve_quota(row.account,row.name) is not True:return "quota"
    claim=ledger.claim(name)
    if not claim:return "cancelled"
    frappe.db.commit()
    # Recheck in fresh transaction after durable claim.
    doc,row=ledger.locked(name)
    if not row or row.state!="Sending" or row.claim_token!=claim:return "cancelled"
    prepared,reason=prepare(doc,row)
    if reason:
        row.update(dict(state="Cancelled",reason=reason,claim_token=""))
        row.save(ignore_permissions=True);frappe.db.commit()
        return reason
    account,payload=prepared
    opaque=ledger.bind_callback(name,claim,payload["to"])
    if not opaque:
        frappe.db.rollback();return "cancelled"
    payload["biz_opaque_callback_data"]=opaque
    frappe.db.commit()
    # The gate remains hard closed in this release, including this sender.
    outcome,provider_id=send(account,payload)
    ledger.finish(name,claim,outcome=outcome,provider_id=provider_id)
    frappe.db.commit()
    return outcome

def send(account,payload):
    if not transport.enabled() or not account_approved(account.name):return "Failed",None
    if account.status!="Active" or account.channel!="WhatsApp" or str(account.url).rstrip("/")!="https://graph.facebook.com" or not re.fullmatch(r"v[0-9]{1,3}\.[0-9]{1,2}",str(account.version)) or not str(account.phone_id).isdecimal():return "Failed",None
    from onechat.whatsapp.accounts import token
    import requests
    try:
        response=requests.post(f"https://graph.facebook.com/{account.version}/{account.phone_id}/messages",
            json=payload,headers={"Authorization":"Bearer "+token(account)},timeout=20,allow_redirects=False)
        if response.status_code!=200:return "Unknown",None
        ids=response.json().get("messages")
        if not isinstance(ids,list) or len(ids)!=1:return "Unknown",None
        provider=ids[0].get("id")
        ledger.provider_key(account.name,provider)
        return "Submitted",provider
    except Exception:
        return "Unknown",None
