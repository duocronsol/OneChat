"""Per-DM, forward-only consent. Not a delivery or routing implementation.

The thread lock serializes all consent changes and timeline boundaries.
Only current, verified, opted-in endpoints may consent. A later change of
endpoint revision or membership interval invalidates the whole consent epoch.
No phone number, proof token, or endpoint identifier is returned to peers.
"""
import json
import frappe
from frappe import _
from onechat.collaboration import threads as t, activity, keys, endpoint_registry as endpoints

DOCTYPE="OneChat DM Sync"


def ready():
    return frappe.db.table_exists(DOCTYPE)


def bindings(raw):
    try:
        value=json.loads(raw or "{}")
        return value if isinstance(value,dict) else {}
    except (TypeError,ValueError):
        return {}


def endpoint_binding(user,account,joined,*,lock=False):
    provider=endpoints.allowed_account(account,user)
    if not provider or not t.registered(user):return None
    row=frappe.db.get_value(endpoints.DOCTYPE,endpoints.key(user,account),
        ["state","revision","sender","message_requested","phone_id","proof_business_id"],as_dict=True,for_update=lock)
    if not row or row.state!="Verified" or not row.sender or not row.message_requested or row.phone_id!=provider.phone_id or row.proof_business_id!=provider.business_id:return None
    return [int(row.revision),int(joined or 0)]


def roster(doc,account,*,lock=False):
    result={}
    if doc.kind!="DM" or not account:return result
    for m in t.member_rows(doc.name,lock=lock):
        user=frappe.db.get_value(t.IDENTITY,m.identity,"user")
        member=t.membership(doc.name,m.identity,lock=lock)
        result[m.identity]=endpoint_binding(user,account,member.joined_seq,lock=lock) if user else None
    return result


def current_consents(saved,current):
    # Invalidate the entire request if ANY recorded binding is stale.
    if len(current)!=2 or any(v is None for v in current.values()):return {}
    if any(i not in current or current[i]!=v for i,v in saved.items()):return {}
    return saved


def projection(doc,ident,row=None):
    if doc.kind!="DM" or not ready():return None
    row=row if row is not None else frappe.db.get_value(DOCTYPE,doc.name,
        ["account","revision","epoch","consents_json","boundary","modified"],as_dict=True)
    saved=bindings(row.consents_json) if row else {}
    current=roster(doc,row.account) if saved else {}
    valid=current_consents(saved,current)
    state="stale" if saved and not valid else "consented" if len(valid)==2 else "requested" if valid else "off"
    from onechat.collaboration import mirror_release
    boundary=mirror_release.boundary(row.account) if row and valid else None
    renewed=bool(boundary and mirror_release.fresh(row.modified,boundary))
    if valid and boundary and not renewed:state="renewal_required"
    return dict(state=state,revision=int(row.revision or 0) if row else 0,
        epoch=int(row.epoch or 0) if row else 0,account=row.account if row and valid else "",
        self_consented=ident in valid,peer_consented=any(i!=ident for i in valid),
        delivery_enabled=bool(state=="consented" and renewed))


@frappe.whitelist(methods=["POST"])
def options(thread):
    doc,ident,_=t.access(thread,t.actor(),lock=True)
    if doc.kind!="DM" or not ready():t.deny()
    user=frappe.session.user
    member=t.membership(thread,ident)
    rows=frappe.get_all(endpoints.DOCTYPE,filters={"agent":user,"state":"Verified","message_requested":1},pluck="account")
    return {"accounts":[a for a in sorted(set(rows)) if endpoint_binding(user,a,member.joined_seq)],
            "sync":projection(doc,ident)}


@frappe.whitelist(methods=["POST"])
def change(thread,action,expected_revision,account=None):
    user=t.actor()
    doc,ident,member=t.access(thread,user,lock=True)
    if doc.kind!="DM" or not ready():t.deny()
    try:expected=endpoints.revision(expected_revision)
    except ValueError:frappe.throw(_("Invalid sync revision."))
    if action not in ("consent","disable"):frappe.throw(_("Invalid sync action."))
    row=frappe.get_doc(DOCTYPE,thread,for_update=True) if frappe.db.exists(DOCTYPE,thread) else None
    if expected!=(int(row.revision or 0) if row else 0):frappe.throw(_("Sync settings changed. Refresh and try again."))
    saved=bindings(row.consents_json) if row else {}
    if action=="disable" and not saved:return projection(doc,ident,row)
    if action=="consent":
        if not isinstance(account,str) or not account or len(account)>140:frappe.throw(_("Select a business account."))
        current=roster(doc,account)
        if len(current)!=2 or not current.get(ident):frappe.throw(_("Verify your WhatsApp endpoint and enable messaging in Profile first."))
        # Both endpoints must be eligible before the request is accepted.
        if any(v is None for v in current.values()):frappe.throw(_("Both agents need verified messaging endpoints on the same business account."))
        from onechat.collaboration import mirror_release
        boundary=mirror_release.boundary(account)
        if saved and boundary and not mirror_release.fresh(row.modified,boundary):
            frappe.throw(_("Turn off the previous sync request and request again after delivery activation."))
        old=current_consents(saved,current) if row and row.account==account else {}
        if saved and row.account!=account:frappe.throw(_("Turn off the existing sync request before changing accounts."))
        if ident in old:return projection(doc,ident,row)
        saved={**old,ident:current[ident]}
        kind="Sync consented" if len(saved)==2 else "Sync requested"
        new_epoch=not old
    else:
        account=""
        saved={}
        kind="Sync disabled"
        new_epoch=True
    if not row:row=frappe.get_doc(dict(doctype=DOCTYPE,thread=thread))
    row.update(dict(account=account,revision=expected+1,epoch=int(row.epoch or 0)+int(new_epoch),
                    consents_json=json.dumps(saved,sort_keys=True),boundary=int(doc.activity_seq or 0)+1))
    row.save(ignore_permissions=True)
    if action=="disable" or new_epoch:
        from onechat.collaboration import mirror_delivery
        mirror_delivery.cancel_planned(doc)
    event_key=keys.digest("onechat:dm-sync:v1",thread,str(expected+1))
    activity.append(doc,event_key,kind,ident)
    activity.invalidate(doc)
    return projection(doc,ident,row)
