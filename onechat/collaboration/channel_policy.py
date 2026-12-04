"""Team eligibility is an additional gate, never a substitute for membership."""
import frappe
from frappe.utils import cint, now_datetime

TEAM = "OneChat Team"
TEAM_MEMBER = "OneChat Team Member"
RESTRICTED = "Team restricted"


def ready():
    from onechat.collaboration import threads as t
    return frappe.db.has_column(t.THREAD,"channel_team") and frappe.db.has_column(t.THREAD,"channel_visibility")


def teams(user):
    return frappe.db.sql("""
        select distinct tm.parent as name, team.team_name as title
        from `tabOneChat Team Member` tm join `tabOneChat Team` team on team.name=tm.parent
        where tm.parenttype='OneChat Team' and tm.parentfield='members' and tm.user=%s
        order by team.team_name,tm.parent
        """,(user,),as_dict=True)


def eligible_team(team,user):
    if not team or not user:
        return False
    return bool(frappe.db.exists(TEAM,team) and frappe.db.exists(TEAM_MEMBER,
        {"parent":team,"parenttype":TEAM,"parentfield":"members","user":user}))


def eligible(doc,user):
    if doc.get("channel_visibility")!=RESTRICTED:
        return True
    return doc.kind=="Channel" and ready() and eligible_team(doc.get("channel_team"),user)


def scope(user, alias="th"):
    """SQL predicate for fixed internal thread alias; parameters never interpolate."""
    if alias!="th":
        raise ValueError("Invalid thread alias")
    if not ready():
        return "", ()
    return """ and (coalesce(th.channel_visibility,'Private')!='Team restricted'
        or (th.kind='Channel' and exists(
            select 1 from `tabOneChat Team Member` tm
            join `tabOneChat Team` team on team.name=tm.parent
            where tm.parent=th.channel_team and tm.parenttype='OneChat Team'
              and tm.parentfield='members' and tm.user=%s)))""", (user,)


def revoke_removed(team,users):
    """Native team save: close membership intervals in the same transaction.
    An owner who loses eligibility is inactive; never elevate another user silently.
    """
    from onechat.collaboration import threads as t, keys, activity
    if not users or not t.ready() or not ready():
        return
    names=frappe.get_all(t.THREAD,filters={"kind":"Channel","channel_visibility":RESTRICTED,
        "channel_team":team},pluck="name",order_by="name asc")
    for name in names:
        doc=t.lock_thread(name)
        revoked=[]
        for user in sorted(set(users)):
            ident=frappe.db.get_value(t.IDENTITY,{"user":user},"name")
            if not ident:
                continue
            key=keys.member_key(name,ident)
            member=frappe.db.get_value(t.MEMBER,key,["active","member_role"],as_dict=True,for_update=True)
            if not member or not member.active:
                continue
            frappe.db.set_value(t.MEMBER,key,{"active":0,"removed_at":now_datetime(),"pinned":0,"muted":0,
                "member_role":"Member","join_blocked":0})
            members=t.member_rows(name,lock=True)
            doc.roster_signature=keys.roster([m.identity for m in members]) if len(members)>=2 else None
            event_key=keys.digest("onechat:team-revocation:v1",name,ident,str(int(doc.activity_seq or 0)+1))
            activity.append(doc,event_key,"Member removed")
            revoked.append(user)
        if revoked:
            activity.invalidate(doc,revoked=revoked)
