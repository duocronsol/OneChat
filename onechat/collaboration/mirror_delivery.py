"""Private UNI-08 ledger primitives. No scheduler, RPC or provider dispatch.

Trusted future coordinator must create plans only on NEW canonical message
events, never backfill. Provider eligibility, messaging windows and quotas
must be checked separately before any network call. Claim must be committed
before provider I/O; uncertain outcomes must not be automatically resent.
No phone numbers, content or raw provider IDs are stored here.
"""
import secrets
import frappe
from onechat.collaboration import dm_sync as sync, threads as t, keys, endpoint_registry as endpoints

DOCTYPE="OneChat Mirror Delivery"
RANK={"Submitted":1,"Delivered":2,"Read":3}
RECEIPTS={"sent":"Submitted","delivered":"Delivered","read":"Read","failed":"Failed"}


def ready():
    return sync.ready() and frappe.db.table_exists(DOCTYPE)


def delivery_key(thread,activity,recipient,epoch):
    return keys.digest("onechat:mirror-delivery:v1",thread,activity,recipient,str(epoch))


def provider_key(account,provider_id):
    if not isinstance(provider_id,str) or not 1<=len(provider_id)<=512:
        raise ValueError("Invalid provider message identifier")
    return keys.digest("onechat:mirror-provider:v1",account,provider_id)


def receipt_state(current,receipt):
    target=RECEIPTS.get(receipt)
    if current not in (*RANK,"Failed") or not target:return current
    if target=="Failed":return "Failed" if current=="Submitted" else current
    if current=="Failed":return target if target in ("Delivered","Read") else current
    return target if RANK[target]>RANK[current] else current


def consent(doc):
    if not ready() or doc.kind!="DM":return None,{}
    row=frappe.db.get_value(sync.DOCTYPE,doc.name,["account","epoch","boundary","consents_json"],as_dict=True,for_update=True)
    if not row or not row.account:return None,{}
    valid=sync.current_consents(sync.bindings(row.consents_json),sync.roster(doc,row.account))
    return (row,valid) if len(valid)==2 else (None,{})


def event(doc,activity):
    return frappe.db.get_value(t.ACTIVITY,activity,["name","thread","kind","activity_seq","actor_identity"],as_dict=True,for_update=True)


def eligible(doc,row,activity):
    settings,valid=consent(doc)
    return bool(settings and row.account==settings.account and row.epoch==settings.epoch
        and activity and activity.thread==doc.name and activity.kind=="Message"
        and activity.activity_seq>settings.boundary and activity.actor_identity in valid
        and row.recipient in valid and row.endpoint_revision==valid[row.recipient][0])


def plan(thread,activity,expected_epoch,*,source=None):
    """Internal-only candidate planning, two endpoints for a OneChat message.
    Caller must supply the epoch captured at creation, not a later epoch.
    No active transport is wired to this function in this release.
    """
    doc=t.lock_thread(thread)
    settings,valid=consent(doc)
    if not settings or type(expected_epoch) is not int or settings.epoch!=expected_epoch:return []
    a=event(doc,activity)
    if not a or a.thread!=thread or a.kind!="Message" or a.activity_seq<=settings.boundary or a.actor_identity not in valid:return []
    if source is not None and source!=a.actor_identity:return []
    result=[]
    for recipient,binding in sorted(valid.items()):
        if recipient==source:continue
        name=delivery_key(thread,activity,recipient,expected_epoch)
        if not frappe.db.exists(DOCTYPE,name):
            frappe.get_doc(dict(doctype=DOCTYPE,record_key=name,thread=thread,activity=activity,
                recipient=recipient,account=settings.account,epoch=expected_epoch,
                endpoint_revision=binding[0],state="Planned")).insert(ignore_permissions=True)
        result.append(name)
    return result


def locked(name):
    """Thread-before-delivery lock ordering. No network operation under this lock."""
    thread=frappe.db.get_value(DOCTYPE,name,"thread")
    if not thread:return None,None
    doc=t.lock_thread(thread)
    return doc,frappe.get_doc(DOCTYPE,name,for_update=True)


def claim(name):
    doc,row=locked(name)
    if not row or row.state!="Planned":return None
    if not eligible(doc,row,event(doc,row.activity)):
        row.update(dict(state="Cancelled",reason="consent_changed"));row.save(ignore_permissions=True)
        return None
    token=secrets.token_hex(32)
    row.update(dict(state="Sending",claim_token=token));row.save(ignore_permissions=True)
    return token


def finish(name,token,*,outcome,provider_id=None):
    """Only a trusted transport worker may record its own claimed result.
    Unknown outcomes are terminal until explicitly reconciled; no blind retry.
    """
    if outcome not in ("Submitted","Failed","Unknown"):raise ValueError("Invalid dispatch outcome")
    doc,row=locked(name)
    if not row or row.state!="Sending" or not token or row.claim_token!=token:return False
    if outcome=="Submitted":
        key=provider_key(row.account,provider_id)
        if frappe.db.exists(DOCTYPE,{"provider_key":key}):
            row.update(dict(state="Unknown",reason="provider_id_conflict",claim_token=""))
            row.save(ignore_permissions=True);return False
        row.provider_key=key
    elif provider_id is not None:raise ValueError("Unexpected provider ID")
    row.update(dict(state=outcome,claim_token="",reason="transport_uncertain" if outcome=="Unknown" else "transport_failed" if outcome=="Failed" else ""))
    row.save(ignore_permissions=True)
    return True


def apply_receipt(account,provider_id,status):
    """Trusted account-authenticated webhook adapter only; not wired yet."""
    name=frappe.db.get_value(DOCTYPE,{"provider_key":provider_key(account,provider_id)},"name")
    if not name:return False
    doc,row=locked(name)
    state=receipt_state(row.state,status)
    if state!=row.state:
        row.state=state;row.save(ignore_permissions=True)
        from onechat.collaboration import activity as timeline
        timeline.invalidate(doc)
    return True


def resolve_reply(account,sender,quoted_id):
    """Trusted signed inbound adapter only. Exact original recipient and epoch.
    Does not ingest the message; caller must dedupe authenticated inbound ID
    and revalidate before inserting under the same transaction/thread lock.
    """
    name=frappe.db.get_value(DOCTYPE,{"provider_key":provider_key(account,quoted_id)},"name")
    if not name:return None
    doc,row=locked(name)
    if row.state not in RANK or not eligible(doc,row,event(doc,row.activity)):return None
    user=frappe.db.get_value(t.IDENTITY,row.recipient,"user")
    if not user or not isinstance(sender,str):return None
    registered=frappe.db.get_value(endpoints.DOCTYPE,endpoints.key(user,account),"sender")
    if not registered or registered!="+"+sender:return None
    return {"thread":doc.name,"identity":row.recipient,"reply_to":row.activity,"epoch":row.epoch}

def visible_summary(thread,rows,identity):
    """Only invoked after the timeline's current membership/sequence checks.
    Authors see counts by state; other members see only their own delivery.
    No phone numbers, provider identifiers, claims, account or recipient
    identities in the response. Missing ledger rows are not failed sends.
    """
    visible={r.name:r.actor_identity for r in rows if r.kind=="Message"}
    if not visible or not ready():return {}
    result={}
    entries=frappe.get_all(DOCTYPE,filters={"thread":thread,"activity":["in",list(visible)]},
        fields=["activity","recipient","state"],limit_page_length=0)
    for r in entries:
        if r.activity not in visible or (visible[r.activity]!=identity and r.recipient!=identity):continue
        if r.state not in ("Planned","Sending","Submitted","Delivered","Read","Failed","Unknown","Cancelled"):continue
        counts=result.setdefault(r.activity,{})
        counts[r.state]=counts.get(r.state,0)+1
    return result
