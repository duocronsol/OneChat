"""Authenticated site-local internal messaging API. Never invokes a provider."""
import frappe
from frappe import _
from frappe.utils import get_datetime

from onechat.collaboration import activity, keys, threads as t

PAGE = 40


@frappe.whitelist(methods=["GET","POST"])
def status():
    from onechat.workspace.session import require_app_user
    require_app_user()
    return {"enabled": bool(t.enabled() and t.registered(frappe.session.user))}


@frappe.whitelist(methods=["POST"])
def open_dm(user: str):
    actor = t.actor()
    thread = t.get_or_create_dm(actor,user)
    doc,ident,_member = t.access(thread,actor,lock=True)
    activity.invalidate(doc)
    return t.describe(doc,ident)


@frappe.whitelist(methods=["POST"])
def create_group(participants, title: str, kind: str, nonce: str):
    actor = t.actor()
    if isinstance(participants,str):
        try:
            participants = frappe.parse_json(participants)
        except (TypeError,ValueError):
            frappe.throw(_("Invalid group details."))
    thread = t.create_group(actor,participants,title,kind,nonce)
    doc,ident,_member = t.access(thread,actor,lock=True)
    activity.invalidate(doc)
    return t.describe(doc,ident)


@frappe.whitelist(methods=["POST"])
def add_member(thread: str, user: str):
    return activity.change_member(thread,t.actor(),user,True)


@frappe.whitelist(methods=["POST"])
def remove_member(thread: str, user: str):
    return activity.change_member(thread,t.actor(),user,False)


@frappe.whitelist(methods=["POST"])
def send_message(thread: str, body: str, nonce: str):
    return activity.post(thread,t.actor(),body,nonce)


def _cursor_int(value):
    if isinstance(value,bool):
        frappe.throw(_("Invalid cursor."))
    try:
        value = int(value)
    except (TypeError,ValueError):
        frappe.throw(_("Invalid cursor."))
    if not 0 <= value <= 2147483647:
        frappe.throw(_("Invalid cursor."))
    return value


@frappe.whitelist(methods=["POST"])
def list_threads(before_time=None,before_name=None):
    user = t.actor()
    ident = t.identity(user)
    if not ident:
        return {"rows":[],"next":None}
    condition = ""
    params = [ident]
    if before_time is not None or before_name is not None:
        if not isinstance(before_name,str) or not keys.KEY.fullmatch(before_name):
            frappe.throw(_("Invalid cursor."))
        try:
            time = get_datetime(before_time)
            if before_time is None: raise ValueError
        except (TypeError,ValueError):
            frappe.throw(_("Invalid cursor."))
        condition = " and (th.last_activity < %s or (th.last_activity = %s and th.name < %s))"
        params += [time,time,before_name]
    rows = frappe.db.sql("""
        select th.name, th.last_activity, m.joined_seq, m.read_seq
        from `tabOneChat Thread Member` m
        join `tabOneChat Thread` th on th.name=m.thread
        where m.identity=%s and m.active=1
        """+condition+" order by th.last_activity desc,th.name desc limit 41",tuple(params),as_dict=True)
    out=[]
    for row in rows[:PAGE]:
        doc=frappe.get_doc(t.THREAD,row.name)
        item=t.describe(doc,ident)
        unread=frappe.db.sql("""select count(*) from `tabOneChat Thread Activity`
            where thread=%s and activity_seq>%s and (actor_identity is null or actor_identity!=%s)
            and kind in ('Message','Call')""",(row.name,max(row.joined_seq or 0,row.read_seq or 0),ident))[0][0]
        item["unread"]=unread
        out.append(item)
    next_page=None
    if len(rows)>PAGE:
        last=rows[PAGE-1]
        next_page={"before_time":str(last.last_activity),"before_name":last.name}
    return {"rows":out,"next":next_page}


@frappe.whitelist(methods=["POST"])
def timeline(thread: str, before=None):
    user=t.actor()
    doc,ident,member=t.access(thread,user,lock=True)
    filters={"thread":thread,"activity_seq":[">",member.joined_seq or 0]}
    if before is not None:
        cursor=_cursor_int(before)
        filters=[["thread","=",thread],["activity_seq",">",member.joined_seq or 0],["activity_seq","<",cursor]]
    rows=frappe.get_all(t.ACTIVITY,filters=filters,
        fields=["name","activity_seq","kind","body","actor_identity","call_status","creation"],
        order_by="activity_seq desc",limit_page_length=PAGE+1)
    out=[]
    labels={}
    for row in rows[:PAGE]:
        actor_id=row.actor_identity
        if actor_id and actor_id not in labels:
            u=frappe.db.get_value(t.IDENTITY,actor_id,"user")
            labels[actor_id]=frappe.db.get_value("OneChat User",{"user":u},"full_name") or _("Former member")
        out.append({"name":row.name,"sequence":row.activity_seq,"kind":row.kind,
            "body":keys.decode_body(row.body) if row.kind=="Message" else None,
            "call_status":row.call_status if row.kind=="Call" else None,
            "author":labels.get(actor_id) or _("System"),"self":actor_id==ident,"creation":row.creation})
    next_page=out[-1]["sequence"] if len(rows)>PAGE else None
    return {"thread":t.describe(doc,ident),"rows":list(reversed(out)),"next":next_page,
            "joined_seq":member.joined_seq or 0,"read_seq":member.read_seq or 0}


@frappe.whitelist(methods=["POST"])
def mark_read(thread: str, sequence):
    doc,_ident,member=t.access(thread,t.actor(),lock=True)
    seq=_cursor_int(sequence)
    if seq > (doc.activity_seq or 0):
        frappe.throw(_("Invalid cursor."))
    new=max(member.read_seq or 0,member.joined_seq or 0,seq)
    if new > (member.read_seq or 0):
        frappe.db.set_value(t.MEMBER,member.name,"read_seq",new,update_modified=False)
    return {"sequence":new}
