"""Private native thread service. External contact/episode models stay untouched."""
import secrets

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from onechat.collaboration import keys

IDENTITY = "OneChat Participant Identity"
THREAD = "OneChat Thread"
MEMBER = "OneChat Thread Member"
ACTIVITY = "OneChat Thread Activity"
TABLES = (IDENTITY, THREAD, MEMBER, ACTIVITY)


def ready():
    return all(frappe.db.table_exists(dt) for dt in TABLES)


def enabled():
    return bool(cint(frappe.conf.get("onechat_internal_collaboration_enabled")) and ready())


def registered(user):
    from onechat.calling.direct_agent import registered as check
    return check(user)


def deny():
    frappe.throw(_("Conversation is not available."), frappe.PermissionError)


def actor():
    user = frappe.session.user
    if not enabled() or not registered(user):
        deny()
    return user


def identity(user, create=False):
    if not registered(user):
        deny()
    if create:
        from onechat.calling.reservations import lock_user
        lock_user(user)
        if not registered(user):
            deny()
    result = frappe.db.get_value(IDENTITY, {"user": user}, "name", for_update=create)
    if not result and create:
        result = secrets.token_hex(32)
        frappe.get_doc({"doctype": IDENTITY, "record_key": result,
                        "user": user}).insert(ignore_permissions=True)
    return result


def lock_thread(thread):
    if not isinstance(thread, str) or not keys.KEY.fullmatch(thread):
        deny()
    if not frappe.db.get_value(THREAD, thread, "name", for_update=True):
        deny()
    return frappe.get_doc(THREAD, thread, for_update=True)


def follow_up_ready():
    return frappe.db.has_column(MEMBER, "follow_up")


def membership(thread, ident, lock=False):
    if not ident:
        deny()
    row = frappe.db.get_value(MEMBER, keys.member_key(thread, ident),
        ["name", "active", "joined_seq", "read_seq", "member_role", "pinned", "muted",
         *(["follow_up"] if follow_up_ready() else [])], as_dict=True, for_update=lock)
    if not row or not row.active:
        deny()
    return row


def access(thread, user, lock=False):
    if not isinstance(thread, str) or not keys.KEY.fullmatch(thread):
        deny()
    ident = identity(user)
    doc = lock_thread(thread) if lock else frappe.get_doc(THREAD, thread) if frappe.db.exists(THREAD, thread) else None
    if not doc:
        deny()
    from onechat.collaboration import channel_policy
    if not channel_policy.eligible(doc,user):
        deny()
    member = membership(thread, ident, lock)
    # No administrative bypass, even for a known thread identifier.
    return doc, ident, member


def add_member_row(thread, ident, role="Member", joined=0):
    key = keys.member_key(thread, ident)
    return frappe.get_doc({"doctype": MEMBER, "record_key": key, "thread": thread,
        "identity": ident, "active": 1, "member_role": role, "joined_seq": joined,
        "read_seq": joined, "joined_at": now_datetime()}).insert(ignore_permissions=True)


def lock_identities(users):
    # Both DM and private call create use sorted User locks first.
    if len(users) != len(set(users)) or not all(registered(u) for u in users):
        deny()
    return {u: identity(u, create=True) for u in sorted(users)}


def get_or_create_dm(a, b, reopen=False):
    if not ready() or a == b:
        deny()
    identities = lock_identities([a, b])
    thread = keys.dm_key(identities[a], identities[b])
    existing = frappe.db.get_value(THREAD, thread, "name", for_update=True)
    if existing:
        doc = lock_thread(thread)
        if doc.kind != "DM":
            deny()
        if reopen:
            from onechat.collaboration.lifecycle import reopen_dm
            reopen_dm(doc,identities[a])
        else:
            for ident in identities.values():
                membership(thread, ident, True)
        return thread
    doc = frappe.get_doc({"doctype": THREAD, "record_key": thread, "kind": "DM",
        "created_by_identity": identities[a], "roster_signature": keys.roster(list(identities.values())),
        "last_activity": now_datetime()}).insert(ignore_permissions=True)
    for ident in identities.values():
        add_member_row(doc.name, ident)
    from onechat.collaboration import audit
    audit.seed_initial(doc,identities[a],[(i,"Member") for i in identities.values()])
    return doc.name


def create_group(user, participants, title, kind, nonce):
    if not ready() or kind not in ("Group", "Channel") or not isinstance(participants, list):
        deny()
    if (not isinstance(nonce, str) or not keys.NONCE.fullmatch(nonce)
        or not isinstance(title, str) or not 1 <= len(title.strip()) <= 100 or "<" in title or ">" in title
        or not 1 <= len(participants) <= 31 or not all(isinstance(u, str) for u in participants)):
        frappe.throw(_("Invalid group details."))
    identities = lock_identities([user, *participants])
    ident = identities[user]
    signature = keys.roster(list(identities.values()))
    thread = keys.digest("onechat:group:v1", ident, nonce)
    if frappe.db.get_value(THREAD, thread, "name", for_update=True):
        doc = lock_thread(thread)
        membership(thread, ident, True)
        # A retry never changes an existing group or grants membership.
        if doc.kind != kind or doc.created_by_identity != ident:
            deny()
        return thread
    doc = frappe.get_doc({"doctype": THREAD, "record_key": thread, "kind": kind,
        "title": title.strip(), "created_by_identity": ident, "roster_signature": signature,
        "last_activity": now_datetime()}).insert(ignore_permissions=True)
    roster=[(member,"Owner" if member==ident else "Member") for member in identities.values()]
    for member,role in roster:
        add_member_row(doc.name,member,role)
    from onechat.collaboration import audit
    audit.seed_initial(doc,ident,roster)
    return doc.name


def member_rows(thread, active=True, lock=False):
    sql = "select identity, member_role from `tabOneChat Thread Member` where thread=%s"
    if active:
        sql += " and active=1"
    sql += " order by creation asc limit 33"
    if lock:
        sql += " for update"
    return frappe.db.sql(sql,(thread,),as_dict=True)


def describe(doc, ident):
    from onechat.collaboration import channel_policy
    members = []
    for member in member_rows(doc.name):
        user = frappe.db.get_value(IDENTITY, member.identity, "user")
        if user and registered(user) and channel_policy.eligible(doc,user):
            label = frappe.db.get_value("OneChat User", {"user": user}, "full_name") or user
            members.append({"user": user, "name": label, "role": member.member_role,
                            "self": member.identity == ident})
    title = doc.title
    if doc.kind == "DM":
        title = next((r["name"] for r in members if not r["self"]), _("Direct message"))
    return {"name": doc.name, "kind": doc.kind, "title": title,
            "can_post": doc.kind!="DM" or len(members)==2,
            "can_recover_owner": doc.kind!="DM" and not any(m.member_role=="Owner" for m in member_rows(doc.name)) and any(m["self"] and m["role"]=="Moderator" for m in members),
            "channel_visibility": doc.get("channel_visibility") or "Private",
            "channel_team": doc.get("channel_team"),
            "channel_role": doc.get("channel_role"),
            "channel_department": doc.get("channel_department"),
            "last_activity": doc.last_activity, "activity_seq": doc.activity_seq or 0,
            "members": members}

def exact_groups(user, participants):
    """Advisory resolution candidates only, recheck membership under lock at use."""
    if not isinstance(participants,list) or not 1 <= len(participants) <= 31:
        deny()
    users = [user, *participants]
    if not all(isinstance(u,str) for u in users) or len(set(users)) != len(users):
        deny()
    identities = [identity(u) for u in users]
    if not all(identities):
        return []
    signature = keys.roster(identities)
    ident = identities[0]
    rows = frappe.db.sql("""
        select th.name from `tabOneChat Thread` th
        join `tabOneChat Thread Member` m on m.thread=th.name
        where th.kind='Group' and th.roster_signature=%s and m.identity=%s and m.active=1
        order by th.name asc limit 21
        """,(signature,ident),as_dict=True)
    return [row.name for row in rows if
        {m.identity for m in member_rows(row.name)} == set(identities)]
