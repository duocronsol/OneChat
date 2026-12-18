"""Authenticated site-local internal messaging API. Never invokes a provider."""
import frappe
from frappe import _
from frappe.utils import get_datetime

from onechat.collaboration import activity, keys, productivity as prod, threads as t, channel_policy

PAGE = 40


@frappe.whitelist(methods=["GET","POST"])
def status():
    from onechat.workspace.session import require_app_user
    require_app_user()
    from onechat.collaboration import media, channels
    enabled=bool(t.enabled() and t.registered(frappe.session.user))
    return {"enabled":enabled,"attachments":bool(enabled and media.ready()),
            "public_channels":bool(enabled and channels.enabled()),
            **{k:bool(enabled and v) for k,v in channels.capabilities().items()}}


@frappe.whitelist(methods=["POST"])
def open_dm(user: str):
    actor = t.actor()
    thread = t.get_or_create_dm(actor,user,reopen=True)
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
def send_message(thread: str, body: str, nonce: str, reply_to=None, mentions=None):
    return activity.post(thread,t.actor(),body,nonce,reply_to,mentions)


@frappe.whitelist(methods=["POST"])
def set_reaction(thread: str, name: str, reaction: str, enabled):
    return prod.set_reaction(thread,t.actor(),name,reaction,enabled)


@frappe.whitelist(methods=["POST"])
def set_preference(thread: str, field: str, enabled):
    return prod.preference(thread,t.actor(),field,enabled)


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
def list_threads(before_time=None,before_name=None,before_pin=None,query=None,view=None,activity_filter="all",kind=None):
    user = t.actor()
    if kind not in (None,"Channel","Group","DM"):
        frappe.throw(_("Invalid conversation kind."))
    ident = t.identity(user)
    if not ident:
        return {"rows":[],"next":None}
    condition, scope_params = channel_policy.scope(user)
    params = [ident, *scope_params]
    if kind is not None:
        condition += " and th.kind=%s"
        params.append(kind)
    if view not in (None,"all","unread","mentions","followups"):
        frappe.throw(_("Invalid view."))
    follow_up_sql="coalesce(m.follow_up,0)" if t.follow_up_ready() else "0"
    if view=="followups":
        condition += " and "+follow_up_sql+"=1"
    if activity_filter not in ("all","chats","calls","active","missed"):
        frappe.throw(_("Invalid activity filter."))
    if activity_filter != "all":
        kinds={"chats":"Message","calls":"Call","active":"Call","missed":"Call"}
        condition += " and exists(select 1 from `tabOneChat Thread Activity` a where a.thread=th.name and a.activity_seq>m.joined_seq"
        if activity_filter in ("calls","active"):
            condition += " and a.kind in ('Call','Conference')"
        else:
            condition += " and a.kind=%s"
            params.append(kinds[activity_filter])
        if activity_filter=="active":
            condition += " and a.call_status in ('Ringing','Connecting','Connected')"
        elif activity_filter=="missed":
            condition += " and a.call_status='Missed'"
        condition += ")"
    if query is not None and (not isinstance(query,str) or len(query)>100):
        frappe.throw(_("Invalid search."))
    if query and query.strip():
        term=query.strip()
        condition += """ and (locate(%s,coalesce(th.title,''))>0 or (th.kind='DM' and exists(
            select 1 from `tabOneChat Thread Member` p join `tabOneChat Participant Identity` i on i.name=p.identity
            join `tabOneChat User` u on u.user=i.user join `tabUser` fu on fu.name=i.user
            where p.thread=th.name and p.active=1 and p.identity!=m.identity and u.enabled=1 and fu.enabled=1
            and locate(%s,coalesce(u.full_name,i.user))>0)))"""
        params += [term,term]
    if view in ("unread","mentions"):
        condition += """ and exists(select 1 from `tabOneChat Thread Activity` a where a.thread=th.name
            and a.activity_seq>greatest(m.joined_seq,m.read_seq) and (a.actor_identity is null or a.actor_identity!=m.identity)
            and a.kind in ('Message','Call','Conference')"""
        if view=="mentions":
            condition += " and locate(%s,a.mentions_json)>0"
            params.append('"'+ident+'"')
        condition += ")"

    if before_time is not None or before_name is not None or before_pin is not None:
        if not isinstance(before_name,str) or not keys.KEY.fullmatch(before_name):
            frappe.throw(_("Invalid cursor."))
        try:
            time = get_datetime(before_time)
            if before_time is None: raise ValueError
        except (TypeError,ValueError):
            frappe.throw(_("Invalid cursor."))
        pin=_cursor_int(before_pin if before_pin is not None else 0)
        if pin not in (0,1): frappe.throw(_("Invalid cursor."))
        condition += " and (coalesce(m.pinned,0)<%s or (coalesce(m.pinned,0)=%s and (th.last_activity < %s or (th.last_activity = %s and th.name < %s))))"
        params += [pin,pin,time,time,before_name]
    rows = frappe.db.sql("""
        select th.name, th.last_activity, m.joined_seq, m.read_seq, coalesce(m.pinned,0) as pinned, coalesce(m.muted,0) as muted, """+follow_up_sql+""" as follow_up
        from `tabOneChat Thread Member` m
        join `tabOneChat Thread` th on th.name=m.thread
        where m.identity=%s and m.active=1
        """+condition+" order by pinned desc,th.last_activity desc,th.name desc limit 41",tuple(params),as_dict=True)
    out=[]
    for row in rows[:PAGE]:
        doc=frappe.get_doc(t.THREAD,row.name)
        item=t.describe(doc,ident)
        unread=frappe.db.sql("""select count(*) from `tabOneChat Thread Activity`
            where thread=%s and activity_seq>%s and (actor_identity is null or actor_identity!=%s)
            and kind in ('Message','Call','Conference')""",(row.name,max(row.joined_seq or 0,row.read_seq or 0),ident))[0][0]
        item["unread"]=unread
        item["pinned"]=bool(row.pinned)
        item["muted"]=bool(row.muted)
        item["follow_up"]=bool(row.follow_up)
        latest=frappe.get_all(t.ACTIVITY,filters={"thread":row.name,"activity_seq":[">",row.joined_seq or 0],"kind":["in",["Message","Call","Conference"]]},fields=["kind","body","call_status","creation"],order_by="activity_seq desc",limit_page_length=1)
        item["preview"]=(keys.decode_body(latest[0].body)[:140] if latest[0].kind=="Message" else _("Call activity")) if latest else ""
        item["preview_kind"]=latest[0].kind if latest else None
        out.append(item)
    next_page=None
    if len(rows)>PAGE:
        last=rows[PAGE-1]
        next_page={"before_time":str(last.last_activity),"before_name":last.name,"before_pin":int(last.pinned)}
    return {"rows":out,"next":next_page}


@frappe.whitelist(methods=["POST"])
def timeline(thread: str, before=None):
    user=t.actor()
    doc,ident,member=t.access(thread,user,lock=True)
    filters={"thread":thread,"activity_seq":[">",member.joined_seq or 0]}
    if before is not None:
        cursor=_cursor_int(before)
        filters=[["thread","=",thread],["activity_seq",">",member.joined_seq or 0],["activity_seq","<",cursor]]
    from onechat.collaboration import audit
    audit_fields=list(audit.FIELDS) if audit.ready() else []
    rows=frappe.get_all(t.ACTIVITY,filters=filters,
        fields=["name","activity_seq","kind","body","actor_identity","call_status","creation","reply_to","mentions_json",*audit_fields],
        order_by="activity_seq desc",limit_page_length=PAGE+1)
    out=[]
    labels={}
    reactions=prod.reaction_summary(thread,rows[:PAGE],member,ident)
    from onechat.collaboration import media
    attachments=media.metadata(rows[:PAGE])
    from onechat.collaboration import mirror_delivery
    delivery=mirror_delivery.visible_summary(thread,rows[:PAGE],ident) if doc.kind=="DM" else {}
    for row in rows[:PAGE]:
        actor_id=row.actor_identity
        if actor_id and actor_id not in labels:
            u=frappe.db.get_value(t.IDENTITY,actor_id,"user")
            labels[actor_id]=frappe.db.get_value("OneChat User",{"user":u},"full_name") or _("Former member")
        out.append({"name":row.name,"sequence":row.activity_seq,"kind":row.kind,
            "body":keys.decode_body(row.body) if row.kind=="Message" else None,
            "call_status":row.call_status if row.kind in ("Call","Conference") else None,
            "author":labels.get(actor_id) or _("System"),"self":actor_id==ident,"creation":row.creation,
            **prod.message_extras(row,thread,member,ident),"reactions":reactions.get(row.name,[]),"attachment":attachments.get(row.name),
            "membership_audit":audit.projection(row),"mirror_delivery":delivery.get(row.name)})
    next_page=out[-1]["sequence"] if len(rows)>PAGE else None
    from onechat.collaboration import dm_sync
    return {"thread":t.describe(doc,ident),"sync":dm_sync.projection(doc,ident),"rows":list(reversed(out)),"next":next_page,
            "joined_seq":member.joined_seq or 0,"read_seq":member.read_seq or 0,
            "pinned":bool(member.pinned),"muted":bool(member.muted),
            "follow_up":bool(member.get("follow_up")),"follow_up_supported":t.follow_up_ready()}


@frappe.whitelist(methods=["POST"])
def mark_read(thread: str, sequence):
    doc,_ident,member=t.access(thread,t.actor(),lock=True)
    seq=_cursor_int(sequence)
    if seq > (doc.activity_seq or 0):
        frappe.throw(_("Invalid cursor."))
    new=max(member.read_seq or 0,member.joined_seq or 0,seq)
    if new > (member.read_seq or 0):
        frappe.db.set_value(t.MEMBER,member.name,"read_seq",new,update_modified=False)
        try:
            frappe.publish_realtime("onechat_internal_activity",{},user=frappe.session.user,after_commit=True)
            frappe.publish_realtime("onechat_internal_read",{},user=frappe.session.user,after_commit=True)
        except Exception: pass
    return {"sequence":new}


@frappe.whitelist(methods=["POST"])
def mark_unread(thread: str):
    """Mark the latest visible incoming message/call unread for this member only."""
    doc,ident,member=t.access(thread,t.actor(),lock=True)
    rows=frappe.db.sql("""select activity_seq from `tabOneChat Thread Activity`
        where thread=%s and activity_seq>%s and (actor_identity is null or actor_identity!=%s)
        and kind in ('Message','Call','Conference') order by activity_seq desc limit 1""",
        (doc.name,member.joined_seq or 0,ident))
    if not rows:
        return {"sequence":int(member.read_seq or 0),"unread":False}
    new=max(int(member.joined_seq or 0),min(int(member.read_seq or 0),int(rows[0][0])-1))
    if new!=int(member.read_seq or 0):
        frappe.db.set_value(t.MEMBER,member.name,"read_seq",new,update_modified=False)
        try:frappe.publish_realtime("onechat_internal_activity",{},user=frappe.session.user,after_commit=True)
        except Exception:pass
    return {"sequence":new,"unread":True}


@frappe.whitelist(methods=["POST"])
def inbox_counts():
    user=t.actor()
    ident=t.identity(user)
    totals={kind:{"open":0,"unread":0,"mentions":0,"followups":0} for kind in ("Channel","Group","DM")}
    if not ident:
        return {"open":0,"unread":0,"mentions":0,"followups":0,"by_kind":totals}
    restriction, scope_params = channel_policy.scope(user)
    follow_up_sql="coalesce(sum(case when m.follow_up=1 then 1 else 0 end),0)" if t.follow_up_ready() else "0"
    result=frappe.db.sql("""
      select th.kind,count(*) as open_count, """+follow_up_sql+""" as followups,
        coalesce(sum(case when exists(select 1 from `tabOneChat Thread Activity` a
          where a.thread=m.thread and a.activity_seq>greatest(m.joined_seq,m.read_seq)
          and (a.actor_identity is null or a.actor_identity!=m.identity) and a.kind in ('Message','Call','Conference')) then 1 else 0 end),0) as unread,
        coalesce(sum(case when exists(select 1 from `tabOneChat Thread Activity` a
          where a.thread=m.thread and a.activity_seq>greatest(m.joined_seq,m.read_seq)
          and a.kind='Message' and locate(%s,a.mentions_json)>0) then 1 else 0 end),0) as mentions
      from `tabOneChat Thread Member` m join `tabOneChat Thread` th on th.name=m.thread where m.identity=%s and m.active=1
      """+restriction+" group by th.kind",('"'+ident+'"',ident,*scope_params),as_dict=True)
    for row in result:
        if row.kind in totals:
            totals[row.kind]={"open":int(row.open_count),"unread":int(row.unread),"mentions":int(row.mentions),"followups":int(row.followups)}
    return {**{key:sum(row[key] for row in totals.values()) for key in ("open","unread","mentions","followups")},"by_kind":totals}
