"""Private group/channel governance. Global app roles never grant membership."""
import frappe
from frappe import _
from frappe.utils import now_datetime
from onechat.collaboration import threads as t,keys,activity,audit

def event(doc,actor,target,kind,reason,previous=None,new=None):
    k=keys.digest("onechat:governance:v1",doc.name,target,str(int(doc.activity_seq or 0)+1),kind)
    activity.append(doc,k,kind,actor,**audit.fields(target,reason,previous,new))
    activity.invalidate(doc)

def owner_target(thread,user,target):
    if user==target or not isinstance(target,str):
        t.deny()
    doc,ident,member=t.access(thread,user,lock=True)
    if doc.kind=="DM" or member.member_role!="Owner":
        t.deny()
    from onechat.collaboration import channel_policy
    if not channel_policy.eligible(doc,target):
        t.deny()
    other=t.identity(target)
    target_member=t.membership(thread,other,True)
    return doc,ident,member,other,target_member

@frappe.whitelist(methods=["POST"])
def set_role(thread:str,user:str,role:str):
    actor=t.actor()
    if role not in ("Moderator","Member"):
        t.deny()
    doc,ident,_member,target,target_member=owner_target(thread,actor,user)
    if target_member.member_role=="Owner":
        t.deny()
    if target_member.member_role!=role:
        frappe.db.set_value(t.MEMBER,target_member.name,"member_role",role)
        event(doc,ident,target,"Role changed","role_changed",target_member.member_role,role)
    return {"ok":True}

@frappe.whitelist(methods=["POST"])
def transfer_ownership(thread:str,user:str):
    actor=t.actor()
    doc,ident,member,target,target_member=owner_target(thread,actor,user)
    if target_member.member_role=="Owner":
        t.deny()
    frappe.db.set_value(t.MEMBER,member.name,"member_role","Member")
    frappe.db.set_value(t.MEMBER,target_member.name,"member_role","Owner")
    event(doc,ident,target,"Ownership transferred","ownership_transfer",target_member.member_role,"Owner")
    return {"ok":True}

@frappe.whitelist(methods=["POST"])
def leave(thread:str):
    user=t.actor()
    doc,ident,member=t.access(thread,user,lock=True)
    if doc.kind=="DM":
        t.deny()
    if member.member_role=="Owner":
        frappe.throw(_("Transfer ownership before leaving this conversation."))
    values={"active":0,"removed_at":now_datetime(),"pinned":0,"muted":0}
    if t.follow_up_ready():
        values["follow_up"]=0
    if frappe.db.has_column(t.MEMBER,"join_blocked"):
        values["join_blocked"]=0
    frappe.db.set_value(t.MEMBER,member.name,values)
    members=t.member_rows(thread,lock=True)
    doc.roster_signature=keys.roster([m.identity for m in members]) if len(members)>=2 else None
    key=keys.digest("onechat:membership-event:v1",thread,ident,str(int(doc.activity_seq or 0)+1))
    activity.append(doc,key,"Member removed",ident,**audit.fields(ident,"left",previous=member.member_role))
    activity.invalidate(doc,revoked=(user,))
    return {"ok":True}


@frappe.whitelist(methods=["POST"])
def recover_ownership(thread:str):
    """An existing eligible moderator can explicitly recover orphan ownership.
    No administrator override, no self-promotion while an active owner exists.
    """
    from onechat.collaboration import channel_policy
    user=t.actor()
    doc,ident,member=t.access(thread,user,lock=True)
    if doc.kind=="DM" or member.member_role!="Moderator":
        t.deny()
    for row in t.member_rows(thread,lock=True):
        if row.member_role=="Owner":
            # Require lifecycle reconciliation of the old owner first; do not
            # allow two active Owner rows even if one owner is disabled.
            t.deny()
    if not channel_policy.eligible(doc,user):
        t.deny()
    frappe.db.set_value(t.MEMBER,member.name,"member_role","Owner")
    event(doc,ident,ident,"Ownership transferred","ownership_recovery",member.member_role,"Owner")
    return {"ok":True}
