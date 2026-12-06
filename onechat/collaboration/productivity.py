"""Permission-scoped replies, explicit mentions, reactions, and preferences."""
import json
import frappe
from frappe import _
from onechat.collaboration import keys, threads as t

REACTION = "OneChat Thread Reaction"
REACTIONS = ("like", "heart", "laugh", "celebrate", "acknowledge")


def visible_message(thread, name, member):
    if not isinstance(name,str) or not keys.KEY.fullmatch(name):
        t.deny()
    row = frappe.db.get_value(t.ACTIVITY,name,
        ["name","thread","kind","activity_seq","body","actor_identity"],as_dict=True,for_update=True)
    if not row or row.thread != thread or row.kind != "Message" or row.activity_seq <= (member.joined_seq or 0):
        t.deny()
    return row


def parse_mentions(value):
    if value is None or value == "":
        return []
    if isinstance(value,str):
        try:
            value=json.loads(value)
        except (ValueError,TypeError):
            frappe.throw(_("Invalid mentions."))
    if not isinstance(value,list) or len(value)>31 or not all(isinstance(v,str) and 0<len(v)<=140 for v in value):
        frappe.throw(_("Invalid mentions."))
    return sorted(set(value))


def mention_identities(thread, users, author):
    if not users:
        return []
    from onechat.collaboration import channel_policy
    doc=frappe.get_doc(t.THREAD,thread)
    current = {m.identity for m in t.member_rows(thread,lock=True)}
    result=[]
    for user in users:
        ident=t.identity(user)
        if not ident or ident not in current or ident==author or not channel_policy.eligible(doc,user):
            t.deny()
        result.append(ident)
    return sorted(set(result))


def mentions_of(row):
    try:
        value=json.loads(row.mentions_json or "[]")
        return value if isinstance(value,list) else []
    except (ValueError,TypeError):
        return []


def message_extras(row, thread, member, ident):
    reply=None
    if row.reply_to:
        ref=frappe.db.get_value(t.ACTIVITY,row.reply_to,["thread","kind","activity_seq","body"],as_dict=True)
        if ref and ref.thread==thread and ref.kind=="Message" and ref.activity_seq>(member.joined_seq or 0):
            reply={"name":row.reply_to,"body":keys.decode_body(ref.body)[:180]}
    return {"reply":reply,"mentioned":ident in mentions_of(row)}


def reaction_summary(thread, rows, member, ident):
    names=[r.name for r in rows if r.kind=="Message" and r.activity_seq>(member.joined_seq or 0)]
    if not names or not frappe.db.table_exists(REACTION):
        return {}
    placeholders=",".join(["%s"]*len(names))
    records=frappe.db.sql("""select r.activity,r.reaction,count(*) as total,
        max(case when r.identity=%s then 1 else 0 end) as mine
        from `tabOneChat Thread Reaction` r
        join `tabOneChat Thread Member` m on m.identity=r.identity and m.thread=r.thread
        join `tabOneChat Thread Activity` a on a.name=r.activity and a.thread=r.thread
        where r.thread=%s and r.activity in ("""+placeholders+""")
          and m.active=1 and a.activity_seq>m.joined_seq
          and r.creation>=m.joined_at
        group by r.activity,r.reaction""",(ident,thread,*names),as_dict=True)
    out={}
    for r in records:
        if r.reaction in REACTIONS:
            out.setdefault(r.activity,[]).append({"reaction":r.reaction,"count":int(r.total),"mine":bool(r.mine)})
    return out


def set_reaction(thread,user,name,reaction,enabled):
    from onechat.collaboration import activity
    if reaction not in REACTIONS or enabled not in (0,1,False,True,"0","1"):
        frappe.throw(_("Invalid reaction."))
    doc,ident,member=t.access(thread,user,lock=True)
    visible_message(thread,name,member)
    key=keys.digest("onechat:reaction:v1",thread,name,ident,reaction)
    existing=frappe.db.get_value(REACTION,key,"name",for_update=True)
    if int(enabled) and not existing:
        frappe.get_doc({"doctype":REACTION,"record_key":key,"thread":thread,"activity":name,
            "identity":ident,"reaction":reaction}).insert(ignore_permissions=True)
        activity.invalidate(doc)
    elif not int(enabled) and existing:
        frappe.delete_doc(REACTION,key,ignore_permissions=True)
        activity.invalidate(doc)
    return {"ok":True}


def preference(thread,user,field,enabled):
    if field not in ("pinned","muted","follow_up") or enabled not in (0,1,False,True,"0","1"):
        frappe.throw(_("Invalid preference."))
    _doc,_ident,member=t.access(thread,user,lock=True)
    if field=="follow_up" and not t.follow_up_ready():
        frappe.throw(_("Personal follow-ups require a site update."))
    frappe.db.set_value(t.MEMBER,member.name,field,int(enabled),update_modified=False)
    try: frappe.publish_realtime("onechat_internal_activity",{},user=user,after_commit=True)
    except Exception: pass
    return {field:bool(int(enabled))}
