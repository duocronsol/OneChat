"""Bounded trusted text worker. No whitelisted methods or history replay.

A claim and callback binding are committed before provider I/O. The final
transaction fences current consent, participant endpoints, policy and account
until the bounded submit returns. An uncertain outcome is never retried.
"""
import re
import frappe
from frappe.utils import now_datetime,add_to_date,get_datetime
from onechat.collaboration import mirror_release as release
from onechat.collaboration import mirror_transport as transport, mirror_delivery as ledger
from onechat.collaboration import mirror_window as windows, endpoint_registry as endpoints, threads as t, keys

MAX_AGE_MINUTES=5
BATCH=40

def account_approved(account):
    return bool(release.boundary(account))

def prepare(doc,row,*,final=False):
    boundary=release.boundary(row.account,lock=final)
    if not transport.enabled() or not t.enabled() or not boundary:
        return None,"disabled"
    if not release.fresh(row.creation,boundary) or get_datetime(row.creation)<=add_to_date(now_datetime(),minutes=-MAX_AGE_MINUTES):
        return None,"activation_or_age"
    # Policy row is locked by the final boundary read; the account lock
    # serializes metadata changes and all submissions on that account.
    account=frappe.get_doc(endpoints.ACCOUNT,row.account,for_update=final)
    settings,_=ledger.consent(doc,lock_endpoints=final)
    event=ledger.event(doc,row.activity)
    if not settings or not release.fresh(settings.modified,boundary) or not event or not release.fresh(event.creation,boundary) or not ledger.eligible(doc,row,event,lock_endpoints=final):
        return None,"consent_changed"
    user=frappe.db.get_value(t.IDENTITY,row.recipient,"user")
    if not user:return None,"endpoint_unavailable"
    sender=frappe.db.get_value(endpoints.DOCTYPE,endpoints.key(user,row.account),"sender")
    if not isinstance(sender,str) or not endpoints.PHONE.fullmatch(sender):
        return None,"endpoint_unavailable"
    if not windows.open_window(row.account,sender[1:]):
        return None,"window_closed"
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

def cancel(doc,row,reason):
    row.update(dict(state="Cancelled",reason=reason,claim_token=""))
    row.save(ignore_permissions=True)
    ledger.notify(doc)

def users_for(name):
    thread=frappe.db.get_value(ledger.DOCTYPE,name,"thread")
    if not thread:return []
    return sorted({u for m in t.member_rows(thread) if (u:=frappe.db.get_value(t.IDENTITY,m.identity,"user"))})

def dispatch(name,*,reserve_quota=None):
    """Fresh worker transaction only. Linearize submit before revocation.

    The first transaction claims one immutable activity; provider I/O is
    prohibited until a durable claim and callback binding exist. Restart
    or uncertain submit cannot resend. Final User -> thread -> policy ->
    account -> endpoint locks fence offboarding, consent and endpoint revocation.
    Provider I/O under these locks is deliberately short and serialized.
    """
    if not transport.enabled() or not ledger.ready():return "disabled"
    doc,row=ledger.locked(name)
    if not row or row.state!="Planned":return "not_planned"
    prepared,reason=prepare(doc,row)
    if reason:
        cancel(doc,row,reason);frappe.db.commit();return reason
    if reserve_quota is None:
        from onechat.collaboration.mirror_quota import reserve as reserve_quota
    if reserve_quota(row.account,row.name) is not True:
        cancel(doc,row,"quota");frappe.db.commit();return "quota"
    claim=ledger.claim(name)
    if not claim:
        frappe.db.commit();return "cancelled"
    opaque=ledger.bind_callback(name,claim,prepared[1]["to"])
    if not opaque:
        frappe.db.rollback();return "cancelled"
    frappe.db.commit()

    # Discover immutable DM identities, end that read snapshot, then acquire
    # User locks in the same order as DM creation and endpoint registration.
    users=users_for(name)
    frappe.db.rollback()
    from onechat.calling.reservations import lock_user
    for user in users:lock_user(user)
    # The agent record itself can be disabled independently of User.
    for user in users:
        frappe.db.get_value("OneChat User",{"user":user},"name",for_update=True)
    # Frappe request-local account/team and view caches must not survive
    # the committed claim into the final authorization transaction.
    frappe.local.onechat_account_teams=None
    frappe.local.onechat_view_filters=None
    doc,row=ledger.locked(name)
    if not row or row.state!="Sending" or row.claim_token!=claim:
        frappe.db.rollback();return "cancelled"
    if len(users)!=2 or users!=users_for(name):
        cancel(doc,row,"consent_changed");frappe.db.commit();return "consent_changed"
    prepared,reason=prepare(doc,row,final=True)
    if reason:
        cancel(doc,row,reason);frappe.db.commit();return reason
    account,payload=prepared
    # Endpoint ownership and revision are locked; confirm callback address
    # still matches the committed callback binding.
    if row.callback_recipient_key!=ledger.recipient_key(row.account,payload["to"]):
        cancel(doc,row,"endpoint_changed");frappe.db.commit();return "endpoint_changed"
    payload["biz_opaque_callback_data"]=opaque
    outcome,provider_id=send(account,payload)
    ledger.finish(name,claim,outcome=outcome,provider_id=provider_id)
    ledger.notify(doc)
    frappe.db.commit()
    return outcome

def queue(name):
    # A Redis outage must not roll back the canonical native message.
    # The bounded scheduler will find the committed plan.
    def submit():
        try:
            frappe.enqueue("onechat.collaboration.mirror_worker.run",queue="short",timeout=60,
                job_id="onechat-mirror-"+name,deduplicate=True,name=name)
        except Exception:pass
    frappe.db.after_commit.add(submit)

def run(name):
    """RQ entrypoint, never log underlying provider request/response data."""
    try:return dispatch(name)
    except Exception:
        frappe.db.rollback()
        # Committed Sending is left for bounded uncertain-claim recovery.
        # Planned is retried only by the bounded sweep, never after a claim.
        return "worker_failed"
    finally:frappe.db.rollback()

def sweep():
    """Bounded reconciliation of missed enqueue and crashed workers."""
    if not ledger.ready():return
    now=now_datetime()
    cutoff=add_to_date(now,minutes=-MAX_AGE_MINUTES)
    names=frappe.get_all(ledger.DOCTYPE,filters={"state":"Planned"},pluck="name",order_by="creation asc",limit_page_length=BATCH)
    frappe.db.rollback()
    for name in names:
        try:
            doc,row=ledger.locked(name)
            if row and row.state=="Planned":
                boundary=release.boundary(row.account)
                if not boundary or not release.fresh(row.creation,boundary) or get_datetime(row.creation)<=cutoff:
                    cancel(doc,row,"disabled_or_expired")
                else:queue(name)
            frappe.db.commit()
        except Exception:frappe.db.rollback()
    names=frappe.get_all(ledger.DOCTYPE,filters={"state":"Sending","claimed_at":["<=",add_to_date(now,minutes=-10)]},pluck="name",order_by="claimed_at asc",limit_page_length=BATCH)
    frappe.db.rollback()
    for name in names:
        try:
            ledger.recover_abandoned(name,at=now)
            frappe.db.commit()
        except Exception:frappe.db.rollback()

def send(account,payload):
    if not transport.enabled() or not account_approved(account.name):return "Failed",None
    if account.status!="Active" or account.channel!="WhatsApp" or str(account.url).rstrip("/")!="https://graph.facebook.com" or not re.fullmatch(r"v[0-9]{1,3}\.[0-9]{1,2}",str(account.version)) or not str(account.phone_id).isdecimal():return "Failed",None
    from onechat.whatsapp.accounts import token
    import requests
    try:
        response=requests.post(f"https://graph.facebook.com/{account.version}/{account.phone_id}/messages",
            json=payload,headers={"Authorization":"Bearer "+token(account)},timeout=(3,7),allow_redirects=False)
        if response.status_code!=200:return "Unknown",None
        ids=response.json().get("messages")
        if not isinstance(ids,list) or len(ids)!=1:return "Unknown",None
        provider=ids[0].get("id")
        ledger.provider_key(account.name,provider)
        return "Submitted",provider
    except Exception:
        return "Unknown",None
