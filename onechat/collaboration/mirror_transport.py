"""Transactional text mirror adapter; account-signed, forward-only delivery.

Known mirror quotes/receipts remain isolated from customer processing even
after transport is disabled. Unquoted inbound traffic is never guessed.
"""
import json
import re
import frappe
from onechat.calling.meta import verify_account_signature, MAX_BODY
from onechat.collaboration import activity, keys, threads as t, mirror_delivery as ledger, mirror_release as release
from onechat.collaboration import endpoint_registry as endpoints

SENDER=re.compile(r"[1-9][0-9]{6,14}\Z")


def enabled():
    return release.enabled()


def enqueue_new(doc,row,*,source=None):
    """Caller holds thread lock; part of the canonical message transaction."""
    if not enabled() or not t.enabled() or not ledger.ready() or doc.kind!="DM" or row.kind!="Message":
        return []
    if source is not None and source!=row.actor_identity:return []
    settings,valid=ledger.consent(doc)
    if not settings:return []
    boundary=release.boundary(settings.account)
    if not boundary or not release.fresh(settings.modified,boundary) or not release.fresh(row.creation,boundary):return []
    from onechat.collaboration import mirror_worker
    names=ledger.plan(doc.name,row.name,int(settings.epoch),source=source)
    for name in names:mirror_worker.queue(name)
    return names


def inbound_key(account,message_id):
    # Provider IDs are never persisted raw in the native timeline.
    return keys.digest("onechat:mirror-inbound:v1",ledger.provider_key(account,message_id))


def authenticated_account(phone_id,business_id,raw,header):
    if not isinstance(phone_id,str) or not phone_id or not isinstance(business_id,str) or not business_id:
        return None
    names=frappe.get_all(endpoints.ACCOUNT,filters=dict(phone_id=phone_id,business_id=business_id,
        channel="WhatsApp"),pluck="name",limit_page_length=2)
    if len(names)!=1:return None
    doc=frappe.get_doc(endpoints.ACCOUNT,names[0])
    if doc.phone_id!=phone_id or doc.business_id!=business_id or doc.channel!="WhatsApp":
        return None
    secret=doc.get_password("app_secret",raise_exception=False)
    return doc.name if verify_account_signature(secret,raw,header) else None


def handle_text(account,message):
    """Internal adapter after account authentication.
    Known mirror quotes fail closed instead of falling into customer flows.
    Unrelated traffic is untouched; ambiguous unquoted routing is not guessed.
    """
    if not isinstance(message,dict):return "unrelated"
    context=message.get("context")
    if not isinstance(context,dict):return "unrelated"
    quoted=context.get("id")
    if not isinstance(quoted,str) or not 1<=len(quoted)<=512:return "unrelated"
    if not frappe.db.exists(ledger.DOCTYPE,{"provider_key":ledger.provider_key(account,quoted)}):
        return "unrelated"
    boundary=release.boundary(account)
    if not enabled() or not t.enabled() or not ledger.ready() or not boundary:return "blocked"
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
    settings,_=ledger.consent(doc)
    if not settings or not release.fresh(settings.modified,boundary):return "blocked"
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


def known_message(account,message):
    if not isinstance(message,dict) or not isinstance(message.get("context"),dict):return False
    quoted=message["context"].get("id")
    return bool(isinstance(quoted,str) and 1<=len(quoted)<=512 and
                frappe.db.exists(ledger.DOCTYPE,{"provider_key":ledger.provider_key(account,quoted)}))

def reserved_status(account,status):
    if not isinstance(status,dict):return False
    opaque=status.get("biz_opaque_callback_data")
    if isinstance(opaque,str) and opaque.startswith(ledger.CALLBACK_PREFIX):return True
    ident=status.get("id")
    return bool(isinstance(ident,str) and 1<=len(ident)<=512 and
                frappe.db.exists(ledger.DOCTYPE,{"provider_key":ledger.provider_key(account,ident)}))

def process_change(value,business_id,raw,header):
    """Filter exact account-bound mirror traffic, including after release off."""
    if not isinstance(value,dict) or not isinstance(value.get("metadata"),dict):return value,[]
    phone=value["metadata"].get("phone_number_id")
    if not isinstance(phone,str) or not phone:return value,[]
    messages=value.get("messages")
    statuses=value.get("statuses")
    messages=messages if isinstance(messages,list) else []
    statuses=statuses if isinstance(statuses,list) else []
    # Ordinary unquoted messages need no extra account verification with the
    # release off. Quote/status candidates require the ledger guard even after
    # shutdown, so old private replies cannot become customer chats.
    possible=any(isinstance(m,dict) and isinstance(m.get("context"),dict) for m in messages) or bool(statuses)
    if not enabled() and not possible:return value,[]
    if not frappe.db.table_exists(ledger.DOCTYPE):return value,[]
    candidates=frappe.get_all(endpoints.ACCOUNT,filters={"phone_id":phone},pluck="name",limit_page_length=2)
    if not candidates:
        if any(isinstance(s,dict) and isinstance(s.get("biz_opaque_callback_data"),str) and s["biz_opaque_callback_data"].startswith(ledger.CALLBACK_PREFIX) for s in statuses):
            raise frappe.PermissionError("Unknown mirror callback account")
        return value,[]
    from onechat.collaboration import mirror_window
    def relevant(a):
        return bool(release.boundary(a) or any(known_message(a,m) for m in messages) or any(reserved_status(a,s) for s in statuses))
    if not any(relevant(a) for a in candidates):return value,[]
    account=authenticated_account(phone,business_id,raw,header)
    if not account:
        raise frappe.PermissionError("Mirror account signature mismatch")
    active=bool(enabled() and t.enabled() and ledger.ready() and release.boundary(account))
    results=[]
    ordinary=[]
    for message in messages:
        if active and isinstance(message,dict):
            # Window evidence only for a currently verified opted-in endpoint.
            sender=message.get("from")
            if isinstance(sender,str) and SENDER.fullmatch(sender) and frappe.db.exists(endpoints.DOCTYPE,{"account":account,"sender":"+"+sender,"state":"Verified","message_requested":1}):
                mirror_window.observe(account,message)
        outcome=handle_text(account,message)
        results.append(outcome)
        if outcome=="unrelated":ordinary.append(message)
    remaining=[]
    for status in statuses:
        handled=False
        if isinstance(status,dict):
            ident=status.get("id")
            handled=ledger.callback_receipt(account,status)
            if not handled and isinstance(ident,str) and 1<=len(ident)<=512 and isinstance(status.get("status"),str) and status["status"] in ledger.RECEIPTS:
                handled=ledger.apply_receipt(account,ident,status["status"])
            # A known status of an unexpected type must not fall through.
            if not handled:handled=reserved_status(account,status)
        results.append("receipt" if handled else "unrelated")
        if not handled:remaining.append(status)
    filtered=dict(value)
    if isinstance(value.get("messages"),list):filtered["messages"]=ordinary
    if isinstance(value.get("statuses"),list):filtered["statuses"]=remaining
    return filtered,results


def ingest_signed(raw,header):
    """Standalone authenticated envelope test/adapter; no commits."""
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
