"""Append-only membership metadata, visible only inside authorized history."""
import frappe
from frappe import _
from onechat.collaboration import threads as t, keys

FIELDS=("membership_target","membership_reason","previous_role","new_role")
KINDS=("Member added","Member removed","Role changed","Ownership transferred")
REASONS=("created","invited","self_join","removed","left","offboard","team_removed",
    "policy_revoked","dm_reopened","role_changed","ownership_transfer","ownership_recovery")
ROLES=("Owner","Moderator","Member")


def ready():
    return frappe.db.table_exists(t.ACTIVITY) and all(frappe.db.has_column(t.ACTIVITY,f) for f in FIELDS)


def fields(target,reason,previous=None,new=None):
    if reason not in REASONS or not isinstance(target,str) or not keys.KEY.fullmatch(target):
        raise ValueError("Invalid membership audit metadata")
    if previous not in (None,*ROLES) or new not in (None,*ROLES):
        raise ValueError("Invalid role transition")
    return dict(zip(FIELDS,(target,reason,previous,new))) if ready() else {}


def seed_initial(doc,actor,roster):
    """New threads only. Do not fabricate historical events for existing threads."""
    if not ready():
        return
    from onechat.collaboration import activity
    for target,role in roster:
        key=keys.digest("onechat:initial-membership:v1",doc.name,target)
        activity.append(doc,key,"Member added",actor,**fields(target,"created",new=role))


def projection(row):
    if row.kind not in KINDS:
        return None
    reason=row.get("membership_reason")
    target=row.get("membership_target")
    if reason not in REASONS or not target:
        return None
    user=frappe.db.get_value(t.IDENTITY,target,"user")
    label=frappe.db.get_value("OneChat User",{"user":user},"full_name") if user else None
    return {"target":label or _("Former member"),"reason":reason,
        "previous_role":row.get("previous_role") or None,"new_role":row.get("new_role") or None}
