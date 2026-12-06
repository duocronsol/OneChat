"""Explicit, opt-in public channel directory. Discovery never grants history."""
import frappe
from frappe import _
from frappe.utils import cint, now_datetime
from onechat.collaboration import threads as t, keys, activity, channel_policy, audit

LIMIT = 40


def enabled():
    return bool(t.enabled() and cint(frappe.conf.get("onechat_public_channels_enabled"))
        and frappe.db.has_column(t.THREAD, "channel_visibility")
        and frappe.db.has_column(t.MEMBER, "join_blocked"))


def restricted_enabled():
    return bool(enabled() and channel_policy.ready())


def department_enabled():
    # Optional ERPNext integration requires explicit activation after real HRMS validation.
    return bool(enabled() and cint(frappe.conf.get("onechat_department_channels_enabled")) and channel_policy.department_ready())


def capabilities():
    return {"restricted_channels":restricted_enabled(),
        "role_channels":bool(enabled() and channel_policy.role_ready()),
        "department_channels":department_enabled()}


@frappe.whitelist(methods=["POST"])
def eligible_teams():
    user=actor()
    return {"rows":channel_policy.teams(user) if restricted_enabled() else []}


@frappe.whitelist(methods=["POST"])
def eligible_targets(kind: str):
    user=actor()
    if kind not in channel_policy.RESTRICTIONS:
        t.deny()
    return {"rows":channel_policy.targets(kind,user) if kind!=channel_policy.DEPARTMENT or department_enabled() else []}


def actor():
    user = t.actor()
    if not enabled():
        t.deny()
    return user


@frappe.whitelist(methods=["POST"])
def discover(query="", after=None, visibility=None, joined_only=0):
    user = actor()
    if not isinstance(query, str) or len(query) > 100 or (after is not None and
            (not isinstance(after, str) or not keys.KEY.fullmatch(after))):
        frappe.throw(_("Invalid channel search."))
    allowed=("Public",*channel_policy.RESTRICTIONS)
    if visibility is not None and visibility not in allowed:
        frappe.throw(_("Invalid channel visibility."))
    if type(joined_only) not in (int,bool,str) or str(joined_only) not in ("0","1","True","False"):
        frappe.throw(_("Invalid channel membership filter."))
    joined_only=str(joined_only) in ("1","True")
    ident = t.identity(user) or ""
    restriction, params = channel_policy.scope(user)
    if visibility is not None:
        restriction+=" and th.channel_visibility=%s"
        params=(*params,visibility)
    if joined_only:
        restriction+=" and m.active=1"

    # Scope predicate denies unsupported/malformed restricted policies.
    kinds = "(\'Public\',\'Team restricted\',\'Role restricted\',\'Department restricted\')" if department_enabled() else "(\'Public\',\'Team restricted\',\'Role restricted\')"
    rows = frappe.db.sql("""
        select th.name, th.title, th.channel_visibility, coalesce(m.active,0) as joined
        from `tabOneChat Thread` th
        left join `tabOneChat Thread Member` m on m.thread=th.name and m.identity=%s
        where th.kind='Channel' and th.channel_visibility in """+kinds+restriction+"""
          and coalesce(m.join_blocked,0)=0
          and locate(%s,coalesce(th.title,''))>0 and th.name>%s
        order by th.name asc limit 41
        """, (ident, *params, query.strip(), after or ""), as_dict=True)
    return {"rows": [{"name":r.name, "title":r.title, "visibility":r.channel_visibility, "joined":bool(r.joined)} for r in rows[:LIMIT]],
            "next":rows[LIMIT-1].name if len(rows)>LIMIT else None}


@frappe.whitelist(methods=["POST"])
def create(title: str, nonce: str, team=None, role=None, department=None):
    user = actor()
    if (not isinstance(title,str) or not 1 <= len(title.strip()) <= 100 or
        any(c in title for c in "<>\x00") or not isinstance(nonce,str) or not keys.NONCE.fullmatch(nonce)):
        frappe.throw(_("Invalid channel details."))
    selected=[(kind,value) for kind,value in ((channel_policy.RESTRICTED,team),
        (channel_policy.ROLE,role),(channel_policy.DEPARTMENT,department)) if value is not None]
    if len(selected)>1:
        t.deny()
    visibility,target=selected[0] if selected else ("Public",None)
    if visibility==channel_policy.DEPARTMENT and not department_enabled():
        t.deny()
    if selected and not channel_policy.eligible_target(visibility,target,user):
        t.deny()
    policy={field:None for field in channel_policy.FIELDS.values()}
    if selected:
        policy[channel_policy.FIELDS[visibility]]=target
    ident = t.identity(user,create=True)
    name = keys.digest("onechat:public-channel:v1",ident,nonce)
    if frappe.db.get_value(t.THREAD,name,"name",for_update=True):
        doc,_,_ = t.access(name,user,lock=True)
        if doc.kind!="Channel" or doc.channel_visibility!=visibility or any((doc.get(f) or None)!=v for f,v in policy.items()) or doc.title!=title.strip():
            t.deny()
        return t.describe(doc,ident)
    doc = frappe.get_doc({"doctype":t.THREAD,"record_key":name,"kind":"Channel",
        "channel_visibility":visibility,**policy,"title":title.strip(),"created_by_identity":ident,
        "last_activity":now_datetime()}).insert(ignore_permissions=True)
    t.add_member_row(name,ident,"Owner")
    audit.seed_initial(doc,ident,[(ident,"Owner")])
    activity.invalidate(doc)
    return t.describe(doc,ident)


@frappe.whitelist(methods=["POST"])
def join(thread: str):
    user = actor()
    ident = t.identity(user,create=True)
    doc = t.lock_thread(thread)
    if doc.kind!="Channel" or doc.channel_visibility not in ("Public",*channel_policy.RESTRICTIONS) or not channel_policy.eligible(doc,user):
        t.deny()
    if doc.channel_visibility==channel_policy.DEPARTMENT and not department_enabled():
        t.deny()
    key = keys.member_key(thread,ident)
    old = frappe.db.get_value(t.MEMBER,key,["active","join_blocked"],as_dict=True,for_update=True)
    if old and old.join_blocked:
        t.deny()
    if old and old.active:
        return t.describe(doc,ident)
    if len(t.member_rows(thread,lock=True))>=32:
        frappe.throw(_("Channel member limit reached."))
    joined = int(doc.activity_seq or 0)
    if old:
        frappe.db.set_value(t.MEMBER,key,{"active":1,"member_role":"Member","joined_seq":joined,
            "read_seq":joined,"joined_at":now_datetime(),"removed_at":None,"pinned":0,"muted":0,"join_blocked":0,**({"follow_up":0} if t.follow_up_ready() else {})})
    else:
        t.add_member_row(thread,ident,joined=joined)
    members = t.member_rows(thread,lock=True)
    doc.roster_signature=keys.roster([m.identity for m in members]) if len(members)>=2 else None
    event_key=keys.digest("onechat:membership-event:v1",thread,ident,str(joined+1))
    activity.append(doc,event_key,"Member added",ident,**audit.fields(ident,"self_join",new="Member"))
    activity.invalidate(doc,extra=(user,))
    return t.describe(doc,ident)
