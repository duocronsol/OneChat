"""Redirect an unclaimed exclusive inbound offer without touching media or IVR deadline."""
import json
import frappe
from frappe import _
from frappe.utils import now_datetime
from onechat.calling import reservations, direct_agent
from onechat.calling.ledger import CALL, account_enabled, lock

MAX_REDIRECTS=5


def ready():
    return frappe.db.has_column(CALL,"queue_redirect_log")


def audit(doc):
    try:
        rows=json.loads(doc.get("queue_redirect_log") or "[]")
        if isinstance(rows,list) and len(rows)<=MAX_REDIRECTS and all(isinstance(r,dict) for r in rows):
            return rows
    except (TypeError,ValueError):
        pass
    return None


def can_redirect(doc,user,now, schema_ready=None):
    history=audit(doc)
    return bool((ready() if schema_ready is None else schema_ready) and history is not None and len(history)<MAX_REDIRECTS
        and doc.status=="Queued" and doc.queue_user==user and doc.provider_accepted
        and doc.queue_since and doc.answer_deadline
        and account_enabled(doc.account) and reservations.is_waiting(doc,now)
        and not reservations.active_owner(doc,now))


def current_history(doc,history):
    return [r for r in history if r.get("epoch")==str(doc.queue_since)]


def allowed_agent(doc,user,history):
    # Do not reuse direct_agent.eligible: it intentionally rejects a user
    # different from the CURRENT exclusive target. Check destination scope.
    from onechat.inbox import visibility
    from onechat.workspace.session import can_read
    visited={r.get("from") for r in current_history(doc,history)}
    return bool(isinstance(user,str) and user and len(user)<=140 and user!=doc.queue_user and user not in visited
        and not (doc.queue_source=="Transfer" and doc.last_transfer_agent==user)
        and direct_agent.registered(user,doc.account)
        and reservations.available_agent(user)
        and visibility.can_see(doc.contact,user)
        and can_read("OneChat Contact",doc.contact,user))


def allowed_team(doc,team,history):
    from onechat.calling.ivr import team_allowed
    if not isinstance(team,str) or not team or len(team)>140 or not team_allowed(doc.account,team):
        return False
    users=frappe.get_all("OneChat Team Member",filters={"parenttype":"OneChat Team","parent":team},pluck="user")
    return any(allowed_agent(doc,user,history) for user in users)


@frappe.whitelist()
def choices(name:str):
    from onechat.calling.agent import guard,require_visible
    guard()
    doc=frappe.get_doc(CALL,name)
    require_visible(doc)
    user=frappe.session.user
    if not can_redirect(doc,user,now_datetime()):
        return {"agents":[],"teams":[]}
    history=audit(doc)
    agents=frappe.get_all("OneChat User",filters={"enabled":1,"availability":"Available"},fields=["user","full_name"],order_by="full_name asc",limit_page_length=200)
    return {"agents":[{"user":r.user,"label":r.full_name or r.user} for r in agents if allowed_agent(doc,r.user,history)],
        "teams":[r.name for r in frappe.get_all("OneChat Team",fields=["name"],order_by="name asc",limit_page_length=200) if allowed_team(doc,r.name,history)]}


@frappe.whitelist(methods=["POST"])
def redirect(name:str, target_type:str, destination:str):
    from onechat.calling.agent import guard,require_visible,public
    from onechat.calling.notify import incoming
    guard()
    user=frappe.session.user
    # Same order as answer/reserve: serialize against this agent's claim,
    # then acquire the durable call row. Destination claim checks row again.
    reservations.lock_user(user)
    doc=lock(name)
    require_visible(doc)
    from onechat.calling.mobile_admission import require_legacy_parent
    require_legacy_parent(name)
    now=now_datetime()
    if not can_redirect(doc,user,now):
        frappe.throw(_("This waiting call can no longer be redirected."),frappe.PermissionError)
    history=audit(doc)
    if target_type=="agent":
        allowed=allowed_agent(doc,destination,history)
    elif target_type=="team":
        allowed=allowed_team(doc,destination,history)
    else:
        allowed=False
    if not allowed:
        frappe.throw(_("Destination is unavailable."),frappe.PermissionError)
    history.append({"from":user,"type":target_type,"to":destination,"at":str(now),"epoch":str(doc.queue_since)})
    doc.queue_redirect_log=json.dumps(history,separators=(",",":"))
    doc.queue_user=destination if target_type=="agent" else None
    doc.queue_team=destination if target_type=="team" else None
    doc.assign_on_connect=0
    # Do not reset queue_since, deadline, source, first_agent_at or provider
    # ownership: the original IVR worker still owns no-answer fallback.
    reservations.clear(doc)
    doc.save(ignore_permissions=True)
    incoming(doc)
    # Don't disclose a newly private queue projection to the previous target.
    return {"ok":True}
