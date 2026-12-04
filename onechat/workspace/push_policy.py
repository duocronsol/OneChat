"""Recipient policy for automatic generic browser alerts, checked at send time."""
import json
import frappe
from frappe.utils import now_datetime
from onechat.workspace import notifications, numbers
from onechat.workspace.session import can_use_app, can_read, is_admin
from onechat.inbox import accounts, visibility


def permitted(user, kind):
    if user == "Guest" or not frappe.db.get_value("User", user, "enabled") or not can_use_app(user):
        return False
    if not frappe.db.exists("OneChat User", {"user": user, "enabled": 1}):
        return False
    settings = notifications.merged(notifications.stored(user))
    if not settings.get("desktop"):
        return False
    # Quiet hours are evaluated in the site's timezone, not browser time.
    if settings.get("quiet"):
        start, end = settings.get("quiet_from"), settings.get("quiet_to")
        if not all(isinstance(t,str) and notifications.TIME.fullmatch(t) for t in (start,end)):
            return False
        current = now_datetime().strftime("%H:%M")
        if start == end or (start <= current < end if start < end else current >= start or current < end):
            return False
    return settings["events"]


def shown(user, account, team):
    # Background workers have no browser Referer. Read saved view preferences
    # directly; do not weaken actual account/team access controls.
    if not account or not accounts.can_use(account,user) or frappe.db.get_value("OneChat Account",account,"status") != "Active":
        return False
    for key, value in ((numbers.KEY,account),(numbers.TEAM_KEY,team)):
        try:
            hidden = json.loads(frappe.defaults.get_user_default(key,user=user) or "[]")
        except (ValueError,TypeError):
            return False
        if not isinstance(hidden,list) or value in hidden:
            return False
    return True


def eligible(kind, source, user):
    events = permitted(user, kind)
    if not events:
        return False
    if kind == "call":
        from onechat.calling.agent import visible, account_enabled
        from onechat.calling.offers import may_answer
        from onechat.calling.reservations import capacity_conflict
        doc = frappe.get_doc("OneChat Voice Call", source)
        return bool(events.get("incoming_calls") and shown(user,doc.account,doc.queue_team)
                    and account_enabled(doc.account) and visible(doc,user)
                    and may_answer(doc,user) and not capacity_conflict(user,doc.name,now_datetime()))
    if kind == "internal_message":
        from onechat.collaboration.alerts import eligible as internal_eligible
        return bool(events.get("internal_messages") and internal_eligible(source,user))
    if kind != "message":
        return False
    from onechat.inbox import service
    msg = frappe.db.get_value("OneChat Message",source,
        ["name","type","content_type","whatsapp_contact","whatsapp_account","creation"],as_dict=True)
    if not msg or msg.type != "Incoming" or msg.content_type in service.NO_REPLY_NEEDED or not msg.whatsapp_contact:
        return False
    row = frappe.db.get_value("OneChat Contact",msg.whatsapp_contact,
        ["name","disable","conversation_status","assigned_to","team","whatsapp_account"],as_dict=True)
    if not row or row.disable or row.conversation_status != "Open":
        return False
    if not shown(user,msg.whatsapp_account,row.team) or not visibility.allowed(row,user) or not can_read("OneChat Contact",row.name,user) or not can_read("OneChat Message",msg.name,user):
        return False
    # Suppress if a qualifying reply already exists for this account.
    if frappe.db.exists("OneChat Message",{"whatsapp_contact":row.name,"whatsapp_account":msg.whatsapp_account,
        "type":"Outgoing","creation":[">=",msg.creation],"source":["in",list(service.ANSWERS)],
        "status":["!=","failed"],"content_type":["!=","reaction"]}):
        return False
    if row.assigned_to == user:
        return bool(events.get("my_messages") or (is_admin(user) and events.get("all_messages")))
    if not row.assigned_to and (not row.team or row.team in visibility.teams_of(user) or is_admin(user)):
        return bool(events.get("new_chat") or (is_admin(user) and events.get("all_messages")))
    return bool(is_admin(user) and events.get("all_messages"))
