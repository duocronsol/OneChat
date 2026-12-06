"""Monotonic, typed internal timeline. No provider messages or media credentials."""
import json
import frappe
from frappe import _
from frappe.utils import now_datetime

from onechat.collaboration import keys, threads as t


def invalidate(doc, extra=(), revoked=()):
    # Advisory event only, scoped to current membership. Removed users receive
    # identifier-free invalidation to clear cached views; reads recheck ACLs.
    from onechat.collaboration import channel_policy
    users = set(revoked) | {u for u in extra if t.registered(u) and channel_policy.eligible(doc,u)}
    try:
        for row in t.member_rows(doc.name, lock=True):
            user = frappe.db.get_value(t.IDENTITY, row.identity, "user")
            if user and t.registered(user) and channel_policy.eligible(doc,user):
                users.add(user)
    except Exception:
        # A failed roster projection must never suppress explicit revocation.
        users = set(revoked)
    for user in users:
        try:
            frappe.publish_realtime("onechat_internal_access_changed" if user in revoked else "onechat_internal_activity", {}, user=user, after_commit=True)
        except Exception:
            pass


def append(doc, key, kind, actor=None, **fields):
    # Caller holds thread lock. Existing events are immutable except the
    # authoritative call status projection (see project_call).
    if frappe.db.get_value(t.ACTIVITY, key, "name", for_update=True):
        return frappe.get_doc(t.ACTIVITY, key)
    seq = int(doc.activity_seq or 0) + 1
    row = frappe.get_doc({"doctype": t.ACTIVITY, "record_key": key,
        "thread": doc.name, "kind": kind, "actor_identity": actor,
        "activity_seq": seq, **fields}).insert(ignore_permissions=True)
    doc.activity_seq = seq
    doc.last_activity = now_datetime()
    doc.save(ignore_permissions=True)
    return row


def post(thread, user, body, nonce, reply_to=None, mentions=None, attachment=None):
    from onechat.collaboration import productivity as prod
    try:
        body = keys.encode_body(body)
    except ValueError:
        frappe.throw(_("Message must contain 1–4000 characters."))
    doc, ident, member = t.access(thread, user, lock=True)
    from onechat.collaboration.lifecycle import dm_can_post
    if not dm_can_post(doc):
        frappe.throw(_("Both participants must reopen this direct conversation before sending."))
    try:
        key = keys.message_key(thread, ident, nonce)
    except ValueError:
        frappe.throw(_("Invalid request."))
    mention_ids = prod.mention_identities(thread,prod.parse_mentions(mentions),ident)
    if reply_to:
        prod.visible_message(thread,reply_to,member)
    else:
        reply_to = None
    encoded_mentions = json.dumps(mention_ids,separators=(",",":"))
    old = frappe.db.get_value(t.ACTIVITY, key, ["name", "body", "activity_seq","reply_to","mentions_json"], as_dict=True, for_update=True)
    from onechat.collaboration import media
    if old:
        saved=frappe.db.get_value(media.ATTACHMENT,old.name,["filename","mime","size_bytes","sha256","voice_note"],as_dict=True) if media.ready() else None
        if bool(saved)!=bool(attachment) or (saved and any(saved[k]!=attachment[k] for k in ("filename","mime","size_bytes","sha256","voice_note"))):
            frappe.throw(_("Invalid request."))
        if (old.body != body or old.activity_seq <= member.joined_seq or (old.reply_to or None)!=reply_to
            or (old.mentions_json or "[]")!=encoded_mentions):
            frappe.throw(_("Invalid request."))
        return {"name": old.name, "activity_seq": old.activity_seq}
    row = append(doc, key, "Message", ident, body=body, source_nonce=nonce, reply_to=reply_to, mentions_json=encoded_mentions)
    if attachment:
        frappe.get_doc({"doctype":media.ATTACHMENT,"activity":row.name,"thread":thread,**attachment}).insert(ignore_permissions=True)
    # Only newly created text messages can enqueue; nonce replays and
    # attachments never backfill. The release gate is closed by default.
    from onechat.collaboration import mirror_transport
    if not attachment:
        mirror_transport.enqueue_new(doc,row)
    invalidate(doc)
    from onechat.collaboration import alerts
    alerts.publish(doc,row)
    return {"name": row.name, "activity_seq": row.activity_seq}


def project_call(call):
    if not call.thread:
        return
    doc = t.lock_thread(call.thread)
    key = keys.digest("onechat:call-activity:v1", doc.name, call.name)
    ident = frappe.db.get_value(t.IDENTITY, {"user": call.caller}, "name")
    row = append(doc, key, "Call", ident, call_session=call.name, call_status=call.status)
    if row.call_status != call.status:
        frappe.db.set_value(t.ACTIVITY, row.name, "call_status", call.status)
        doc.last_activity = now_datetime()
        doc.save(ignore_permissions=True)
    invalidate(doc)


def change_member(thread, user, target, adding):
    # User lock before thread lock; no operations acquire these in reverse.
    target_ident = t.identity(target, create=True) if adding else frappe.db.get_value(t.IDENTITY, {"user": target}, "name")
    doc, ident, member = t.access(thread, user, lock=True)
    if doc.kind == "DM" or member.member_role not in ("Owner","Moderator") or target == user or not target_ident:
        t.deny()
    key = keys.member_key(thread, target_ident)
    old = frappe.db.get_value(t.MEMBER, key, ["name","active","member_role"], as_dict=True, for_update=True)
    if adding:
        from onechat.collaboration import channel_policy
        if not channel_policy.eligible(doc,target):
            t.deny()
        if old and old.active:
            return {"ok": True}
        if len(t.member_rows(thread, lock=True)) >= 32:
            frappe.throw(_("Group member limit reached."))
        # Latest membership interval only: rejoining does not expose any prior
        # private history. Full interval history/audit is a later gate.
        joined = int(doc.activity_seq or 0)
        if old:
            values={"active":1,"joined_seq":joined,"read_seq":joined,"joined_at":now_datetime(),
                "removed_at":None,"pinned":0,"muted":0,"member_role":"Member"}
            if t.follow_up_ready():
                values["follow_up"]=0
            if frappe.db.has_column(t.MEMBER,"join_blocked"):
                values["join_blocked"]=0
            frappe.db.set_value(t.MEMBER,key,values)
        else:
            t.add_member_row(thread,target_ident,joined=joined)
        kind = "Member added"
    else:
        if not old or not old.active:
            return {"ok": True}
        if old.member_role == "Owner" or (member.member_role=="Moderator" and old.member_role!="Member"):
            t.deny()
        values={"active":0,"removed_at":now_datetime()}
        if t.follow_up_ready():
            values["follow_up"]=0
        from onechat.collaboration import channel_policy
        if doc.get("channel_visibility") in ("Public",*channel_policy.RESTRICTIONS) and frappe.db.has_column(t.MEMBER,"join_blocked"):
            values["join_blocked"]=1
        frappe.db.set_value(t.MEMBER,key,values)
        kind = "Member removed"
    members = t.member_rows(thread, lock=True)
    signature = keys.roster([m.identity for m in members]) if len(members) >= 2 else None
    doc.roster_signature = signature
    event_key = keys.digest("onechat:membership-event:v1",thread,target_ident,str(int(doc.activity_seq or 0)+1))
    from onechat.collaboration import audit
    append(doc,event_key,kind,ident,**audit.fields(target_ident,"invited" if adding else "removed",
        previous=None if adding else old.member_role,new="Member" if adding else None))
    invalidate(doc, extra=(target,), revoked=() if adding else (target,))
    return {"ok":True}
