"""UNI-08 transactional text adapter. No network I/O or live activation.

This release has a closed gate, intentionally not a site-config switch:
provider approval, per-account enablement, windows, quotas, delivery worker,
and revocation-race acceptance remain separate release requirements.
The signed adapter reads only the authenticated bytes, not caller-supplied
message objects. It is not whitelisted. The live webhook invokes a closed-gate filter.
"""
import json
import re
import frappe
from onechat.calling.meta import verify_account_signature, MAX_BODY
from onechat.collaboration import activity, keys, threads as t, mirror_delivery as ledger
from onechat.collaboration import endpoint_registry as endpoints

SENDER=re.compile(r"[1-9][0-9]{6,14}\Z")


def enabled():
    return False


def enqueue_new(doc,row,*,source=None):
    """Caller holds thread lock; part of the canonical message transaction."""
    if not enabled() or not t.enabled() or not ledger.ready() or doc.kind!="DM" or row.kind!="Message":
        return []
    if source is not None and source!=row.actor_identity:return []
    settings,valid=ledger.consent(doc)
    if not settings:return []
    from onechat.collaboration import mirror_worker
    if not mirror_worker.account_approved(settings.account):return []
    return ledger.plan(doc.name,row.name,int(settings.epoch),source=source)


def inbound_key(account,message_id):
    # Provider IDs are never persisted raw in the native timeline.
    return keys.digest("onechat:mirror-inbound:v1",ledger.provider_key(account,message_id))


def authenticated_account(phone_id,business_id,raw,header):
    if not isinstance(phone_id,str) or not phone_id or not isinstance(business_id,str) or not business_id:
        return None
    names=frappe.get_all(endpoints.ACCOUNT,filters=dict(phone_id=phone_id,business_id=business_id,
        status="Active",channel="WhatsApp"),pluck="name",limit_page_length=2)
    if len(names)!=1:return None
    doc=frappe.get_doc(endpoints.ACCOUNT,names[0])
    if doc.phone_id!=phone_id or doc.business_id!=business_id or doc.status!="Active" or doc.channel!="WhatsApp":
        return None
    secret=doc.get_password("app_secret",raise_exception=False)
    return doc.name if verify_account_signature(secret,raw,header) else None


def handle_text(account,message):
    """Internal adapter after account authentication.
    Known mirror quotes fail closed instead of falling into customer flows.
    Unrelated traffic is untouched; ambiguous unquoted routing is not guessed.
    """
    if not enabled() or not t.enabled() or not ledger.ready():return "unrelated"
    if not isinstance(message,dict):return "unrelated"
    context=message.get("context")
    if not isinstance(context,dict):return "unrelated"
    quoted=context.get("id")
    if not isinstance(quoted,str) or not 1<=len(quoted)<=512:return "unrelated"
    if not frappe.db.exists(ledger.DOCTYPE,{"provider_key":ledger.provider_key(account,quoted)}):
        return "unrelated"
    sender=message.get("from")
    msgid=message.get("id")
    if context.get("forwarded") or not isinstance(sender,str) or not SENDER.fullmatch(sender):
        return "blocked"
    if not isinstance(msgid,str) or not 1<=len(msgid)<=512 or message.get("type")!="text":
        return "blocked"
    body=message.get("text")
    if not isinstance(body,dict):return "blocked"
    try:encoded=keys.encode_body(body.get("body"))
    except ValueError:return "blocked"
    route=ledger.resolve_reply(account,sender,quoted)
    if not route:return "blocked"
    doc=t.lock_thread(route["thread"])
    from onechat.collaboration.lifecycle import dm_can_post
    if not dm_can_post(doc):return "blocked"
    member=t.membership(doc.name,route["identity"],lock=True)
    seq=frappe.db.get_value(t.ACTIVITY,route["reply_to"],"activity_seq",for_update=True)
    if not seq or seq<=member.joined_seq:return "blocked"
    key=inbound_key(account,msgid)
    existing=frappe.db.get_value(t.ACTIVITY,key,["thread","actor_identity"],as_dict=True,for_update=True)
    if existing:
        return "duplicate" if existing.thread==doc.name and existing.actor_identity==route["identity"] else "blocked"
    row=activity.append(doc,key,"Message",route["identity"],body=encoded,reply_to=route["reply_to"],mentions_json="[]")
    enqueue_new(doc,row,source=route["identity"])
    activity.invalidate(doc)
    from onechat.collaboration import alerts
    alerts.publish(doc,row)
    return "accepted"


def process_change(value,business_id,raw,header):
    """Internal webhook adapter. Return ordinary payload plus classifications.

    Caller passes the change parsed from the same signed bytes. With the
    hard gate closed return the original object, with no extra queries.
    For an active pilot, never fall through with a known mirror quote or
    receipt, even after consent withdrawal. Ordinary traffic remains intact.
    """
    if not enabled() or not t.enabled() or not ledger.ready():return value,[]
    if not isinstance(value,dict):return value,[]
    metadata=value.get("metadata")
    if not isinstance(metadata,dict):return value,[]
    phone=metadata.get("phone_number_id")
    account=authenticated_account(phone,business_id,raw,header)
    if not account:
        # Fail closed on a signature/account mismatch for pilot accounts.
        # The existing global verifier must not authorize another account.
        from onechat.collaboration import mirror_worker
        candidates=frappe.get_all(endpoints.ACCOUNT,filters={"phone_id":phone},pluck="name",limit_page_length=2) if isinstance(phone,str) and phone else []
        if any(mirror_worker.account_approved(a) for a in candidates):
            raise frappe.PermissionError("Mirror account signature mismatch")
        return value,[]
    from onechat.collaboration import mirror_worker, mirror_window
    if not mirror_worker.account_approved(account):return value,[]
    results=[]
    ordinary=[]
    messages=value.get("messages")
    if isinstance(messages,list):
        for message in messages:
            mirror_window.observe(account,message)
            outcome=handle_text(account,message)
            results.append(outcome)
            if outcome=="unrelated":ordinary.append(message)
    statuses=value.get("statuses")
    remaining=[]
    if isinstance(statuses,list):
        for status in statuses:
            handled=False
            if isinstance(status,dict):
                ident=status.get("id")
                handled=ledger.callback_receipt(account,status)
                if not handled and isinstance(ident,str) and 1<=len(ident)<=512 and isinstance(status.get("status"),str) and status["status"] in ledger.RECEIPTS:
                    handled=ledger.apply_receipt(account,ident,status["status"])
            results.append("receipt" if handled else "unrelated")
            if not handled:remaining.append(status)
    filtered=dict(value)
    if isinstance(messages,list):filtered["messages"]=ordinary
    if isinstance(statuses,list):filtered["statuses"]=remaining
    return filtered,results


def ingest_signed(raw,header):
    """Standalone authenticated envelope test/adapter; no commits."""
    if not enabled() or not t.enabled() or not ledger.ready():return []
    if not isinstance(raw,bytes) or len(raw)>MAX_BODY:return []
    try:payload=json.loads(raw)
    except (ValueError,UnicodeError):return []
    if not isinstance(payload,dict) or payload.get("object")!="whatsapp_business_account":return []
    results=[]
    entries=payload.get("entry")
    if not isinstance(entries,list):return []
    for entry in entries:
        if not isinstance(entry,dict) or not isinstance(entry.get("changes"),list):continue
        for change in entry["changes"]:
            if not isinstance(change,dict) or change.get("field")!="messages":continue
            value=change.get("value")
            if not isinstance(value,dict):continue
            _,outcomes=process_change(value,entry.get("id"),raw,header)
            results.extend(outcomes)
    return results
