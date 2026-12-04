"""Explicit channel eligibility is an additional gate, never membership."""
import frappe

TEAM = "OneChat Team"
TEAM_MEMBER = "OneChat Team Member"
RESTRICTED = "Team restricted"
ROLE = "Role restricted"
DEPARTMENT = "Department restricted"
RESTRICTIONS = (RESTRICTED, ROLE, DEPARTMENT)
FIELDS = {RESTRICTED:"channel_team", ROLE:"channel_role", DEPARTMENT:"channel_department"}


def ready():
    from onechat.collaboration import threads as t
    return frappe.db.has_column(t.THREAD,"channel_team") and frappe.db.has_column(t.THREAD,"channel_visibility")


def role_ready():
    from onechat.collaboration import threads as t
    return ready() and frappe.db.has_column(t.THREAD,"channel_role")


def department_ready():
    from onechat.collaboration import threads as t
    return bool(ready() and frappe.db.has_column(t.THREAD,"channel_department")
        and frappe.db.table_exists("Employee") and frappe.db.table_exists("Department")
        and all(frappe.db.has_column("Employee",f) for f in ("user_id","status","department"))
        and frappe.db.has_column("Department","disabled"))


def teams(user):
    return frappe.db.sql("""
        select distinct tm.parent as name, team.team_name as title
        from `tabOneChat Team Member` tm join `tabOneChat Team` team on team.name=tm.parent
        where tm.parenttype='OneChat Team' and tm.parentfield='members' and tm.user=%s
        order by team.team_name,tm.parent
        """,(user,),as_dict=True)


def roles(user):
    if not role_ready():
        return []
    return frappe.db.sql("""
        select distinct r.name, r.role_name as title
        from `tabHas Role` h join `tabRole` r on r.name=h.role
        where h.parenttype='User' and h.parentfield='roles' and h.parent=%s
        and coalesce(r.disabled,0)=0 and r.name not in ('All','Guest','Desk User','Administrator')
        order by r.role_name,r.name
        """,(user,),as_dict=True)


def departments(user):
    if not department_ready():
        return []
    return frappe.db.sql("""
        select distinct d.name, d.department_name as title
        from `tabEmployee` e join `tabDepartment` d on d.name=e.department
        where e.user_id=%s and e.status='Active' and coalesce(d.disabled,0)=0
        order by d.department_name,d.name
        """,(user,),as_dict=True)


def eligible_team(team,user):
    if not team or not user:
        return False
    return bool(frappe.db.exists(TEAM,team) and frappe.db.exists(TEAM_MEMBER,
        {"parent":team,"parenttype":TEAM,"parentfield":"members","user":user}))


def targets(kind,user):
    if kind==RESTRICTED:
        return teams(user) if ready() else []
    if kind==ROLE:
        return roles(user)
    if kind==DEPARTMENT:
        return departments(user)
    return []


def eligible_target(kind,target,user):
    if not isinstance(target,str) or not target or not user:
        return False
    if kind==RESTRICTED:
        return ready() and eligible_team(target,user)
    return any(row.name==target for row in targets(kind,user))


def eligible(doc,user):
    kind=doc.get("channel_visibility") or "Private"
    if kind in ("Private","Public"):
        return True
    return bool(doc.kind=="Channel" and kind in FIELDS and eligible_target(kind,doc.get(FIELDS[kind]),user))


def scope(user, alias="th"):
    """Fail closed for unknown restrictions; fixed identifiers, bound parameters."""
    if alias!="th":
        raise ValueError("Invalid thread alias")
    from onechat.collaboration import threads as t
    if not frappe.db.has_column(t.THREAD,"channel_visibility"):
        return "", ()
    parts=["coalesce(th.channel_visibility,'Private') in ('Private','Public','')"]
    params=[]
    if ready():
        parts.append("""(th.kind='Channel' and th.channel_visibility='Team restricted' and exists(
            select 1 from `tabOneChat Team Member` tm
            join `tabOneChat Team` team on team.name=tm.parent
            where tm.parent=th.channel_team and tm.parenttype='OneChat Team'
            and tm.parentfield='members' and tm.user=%s))""")
        params.append(user)
    if role_ready():
        parts.append("""(th.kind='Channel' and th.channel_visibility='Role restricted' and exists(
            select 1 from `tabHas Role` h join `tabRole` r on r.name=h.role
            where h.parenttype='User' and h.parentfield='roles' and h.parent=%s
            and r.name=th.channel_role and coalesce(r.disabled,0)=0
            and r.name not in ('All','Guest','Desk User','Administrator')))""")
        params.append(user)
    if department_ready():
        parts.append("""(th.kind='Channel' and th.channel_visibility='Department restricted' and exists(
            select 1 from `tabEmployee` e join `tabDepartment` d on d.name=e.department
            where e.user_id=%s and e.status='Active' and d.name=th.channel_department
            and coalesce(d.disabled,0)=0))""")
        params.append(user)
    return " and ("+" or ".join(parts)+")",tuple(params)


def revoke_removed(team,users):
    """Native team save closes removed memberships in the same transaction."""
    from onechat.collaboration import threads as t, lifecycle
    if not users or not t.ready() or not ready():
        return
    names=frappe.get_all(t.THREAD,filters={"kind":"Channel","channel_visibility":RESTRICTED,
        "channel_team":team},pluck="name",order_by="name asc")
    for name in names:
        doc=t.lock_thread(name)
        for user in sorted(set(users)):
            ident=frappe.db.get_value(t.IDENTITY,{"user":user},"name")
            if ident and not eligible(doc,user):
                lifecycle.close_membership(doc,ident,user,"team_removed")
