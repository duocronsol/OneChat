"""Permission-scoped projection of outbound attempts into existing call surfaces.

Never expose provider IDs, device claims, recipient numbers, or SDP. A local
reservation is not a placed call; only provider-bound or dispatched attempts
are visible in the conversation, and cancelled preflight is not a call.
"""
import frappe
from onechat.calling.outbound_attempts import DOCTYPE,ready,TERMINAL,LIVE
from onechat.inbox import accounts,visibility
from onechat.workspace.session import can_read

FIELDS=["name","agent","contact","account","status","creation","connected_at",
        "ended_at","provider_accepted","provider_id","failure_stage"]
PUBLIC_ACTIVE=("Dispatching","Dialing","Ringing","Connecting","Connected","Held","Closing","Unknown")
STAGES={"permission","dispatch_preflight","provider_unknown","provider_identity_conflict",
        "remote_answer","expired_or_disabled","lease_expired","access_revoked","media_lost","agent_ended","hold_unconfirmed","resume_unconfirmed","held_source_unavailable","attended_access_revoked"}

def history_fields():
    return FIELDS + (["issue_conversation"] if frappe.db.has_column(DOCTYPE,"issue_conversation") else []) + (["transfer_count"] if frappe.db.has_column(DOCTYPE,"transfer_count") else [])

def visible(row,user=None):
    user=user or frappe.session.user
    return bool(not getattr(row,"issue_conversation",None) and row.contact and accounts.can_use(row.account,user)
        and visibility.can_see(row.contact,user) and can_read("OneChat Contact",row.contact,user)
        and (row.status in TERMINAL or row.agent==user))

def placed(row):
    # No speculative "Completed call" for cancelled reservations. Unknown
    # sends remain explicit, even if a provider identifier has not arrived.
    return bool(row.status in PUBLIC_ACTIVE or row.provider_id
        or row.failure_stage in ("provider_unknown","provider_identity_conflict"))

def project(row):
    from onechat.calling.history import seconds
    return {"kind":"call","name":row.name,"creation":row.creation,"status":row.status,
        "channel":"WhatsApp","direction":"Outbound","unreviewed":False,
        "accepted_at":None,"first_prompt_at":None,"first_agent_at":row.connected_at,
        "ended_at":row.ended_at,"duration_seconds":seconds(row.connected_at,row.ended_at),
        "steps":[],"handoff_count":0,"transfer_count":int(getattr(row,"transfer_count",0) or 0),
        "provider_accepted":bool(row.provider_accepted),
        "failure_stage":row.failure_stage if row.failure_stage in STAGES else None}

def rows(contact,hidden=(),limit=100):
    if not ready():return []
    filters={"contact":contact}
    if frappe.db.has_column(DOCTYPE,"issue_conversation"):filters["issue_conversation"]=["is","not set"]
    if hidden:filters["account"]=["not in",sorted(hidden)]
    out=[]
    for states in (PUBLIC_ACTIVE,TERMINAL):
        raw=frappe.get_all(DOCTYPE,filters={**filters,"status":["in",list(states)]},
            fields=history_fields(),order_by="creation desc, name desc",limit_page_length=limit+1)
        out.extend(project(row) for row in raw if row.contact==contact and row.account not in hidden
                   and placed(row) and visible(row))
    return out

def invalidate(doc,previous=None):
    # Commit-gated identifier-free event; no request-time or polling chatter.
    try:
        if previous and all(doc.get(k)==previous.get(k) for k in
            ("status","connected_at","ended_at","provider_accepted","failure_stage","agent","transfer_count")):return
        from onechat.inbox.visibility import app_users
        from onechat.calling.activity_events import EVENT
        for user in set(app_users()):
            try:
                if visible(doc,user) or (previous and visible(previous,user)):
                    frappe.publish_realtime(EVENT,{},user=user,after_commit=True)
            except Exception:continue
    except Exception:pass

@frappe.whitelist()
def history(contact=None,days=7,start=0,status=None):
    from frappe.utils import cint,add_to_date,now_datetime
    from onechat.calling.agent import guard
    from onechat.calling.history import serialize,summarize,seconds,PAGE
    from onechat.workspace import numbers
    guard()
    if contact:visibility.check(contact)
    if status and status not in TERMINAL:frappe.throw("Invalid outbound history status.")
    start=min(5000,max(0,cint(start)))
    if not ready():return {"rows":[],"summary":summarize([]),"next_start":start+PAGE,"has_more":False}
    filters={"creation":[">=",add_to_date(now_datetime(),days=-min(90,max(1,cint(days))))],
        "status":status or ["in",list(TERMINAL)]}
    if frappe.db.has_column(DOCTYPE,"issue_conversation"):filters["issue_conversation"]=["is","not set"]
    if contact:filters["contact"]=contact
    hidden=set(numbers.hidden())
    if hidden:filters["account"]=["not in",sorted(hidden)]
    # Only actual attempts reach this projection; cancellation before dial
    # never inflates placed-call metrics. Filter before paging.
    raw=frappe.get_all(DOCTYPE,filters=filters,or_filters=[
        ["provider_id","is","set"],["failure_stage","in",["provider_unknown","provider_identity_conflict"]]],
        fields=history_fields(),order_by="creation desc, name desc",limit_start=start,limit_page_length=PAGE+1)
    rows=[]
    for row in raw[:PAGE]:
        if not placed(row) or not visible(row) or row.account in hidden:continue
        item=project(row)
        item.update(contact=row.contact,account=row.account,agent=row.agent,started_at=row.creation,wait_seconds=None)
        rows.append(item)
    return {"rows":rows,"summary":summarize(rows),"next_start":start+PAGE,"has_more":len(raw)>PAGE and start+PAGE<=5000}
