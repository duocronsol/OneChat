"""Close internal membership intervals on employee offboarding.

Never delete messages or impersonate the employee. Reactivation does not
restore group/channel membership or prior private history.
"""
import frappe
from frappe.utils import now_datetime
from onechat.collaboration import threads as t, keys, activity, audit


def close_membership(doc, ident, user, reason):
    """Caller holds the thread lock. Preserve existing self-join bans."""
    key=keys.member_key(doc.name,ident)
    row=frappe.db.get_value(t.MEMBER,key,["active","member_role"],as_dict=True,for_update=True)
    if not row or not row.active:
        return False
    values={"active":0,"removed_at":now_datetime(),"pinned":0,"muted":0,"member_role":"Member"}
    if t.follow_up_ready():
        values["follow_up"]=0
    frappe.db.set_value(t.MEMBER,key,values)
    members=t.member_rows(doc.name,lock=True)
    doc.roster_signature=keys.roster([m.identity for m in members]) if len(members)>=2 else None
    event_key=keys.digest("onechat:lifecycle:v1",doc.name,ident,reason,str(int(doc.activity_seq or 0)+1))
    activity.append(doc,event_key,"Member removed",**audit.fields(ident,reason,previous=row.member_role))
    activity.invalidate(doc,revoked=(user,))
    return True


def offboard(user):
    """Called inside the native user/agent transaction, including disable/delete."""
    if not user or not t.ready():
        return 0
    # This is a trusted lifecycle transaction, not a user's conversation
    # listing. Resolve current rows through the indexed identity relation.
    rows=frappe.db.sql("""
        select m.thread, m.identity
        from `tabOneChat Thread Member` m
        join `tabOneChat Participant Identity` i on i.name=m.identity
        where i.user=%s and m.active=1
        order by m.thread asc
        """,(user,),as_dict=True)
    closed=0
    for row in rows:
        doc=t.lock_thread(row.thread)
        closed+=int(close_membership(doc,row.identity,user,"offboard"))
    return closed


def reopen_dm(doc,ident):
    """Only the returning participant may explicitly reopen their own DM.
    The other participant's membership and history are not modified.
    """
    if doc.kind!="DM":
        t.deny()
    key=keys.member_key(doc.name,ident)
    row=frappe.db.get_value(t.MEMBER,key,["active"],as_dict=True,for_update=True)
    if not row:
        t.deny()
    if row.active:
        return
    joined=int(doc.activity_seq or 0)
    frappe.db.set_value(t.MEMBER,key,{"active":1,"member_role":"Member","joined_seq":joined,
        "read_seq":joined,"joined_at":now_datetime(),"removed_at":None,"pinned":0,"muted":0,**({"follow_up":0} if t.follow_up_ready() else {})})
    members=t.member_rows(doc.name,lock=True)
    doc.roster_signature=keys.roster([m.identity for m in members]) if len(members)>=2 else None
    event_key=keys.digest("onechat:dm-reopen:v1",doc.name,ident,str(joined+1))
    activity.append(doc,event_key,"Member added",ident,**audit.fields(ident,"dm_reopened",new="Member"))
    activity.invalidate(doc)


def dm_can_post(doc):
    if doc.kind!="DM":
        return True
    rows=t.member_rows(doc.name,lock=True)
    return len(rows)==2 and all(t.registered(frappe.db.get_value(t.IDENTITY,r.identity,"user")) for r in rows)
