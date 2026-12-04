"""Generic internal alerts; never put private content in push or socket payloads."""
import frappe
from frappe.utils import now_datetime, add_to_date
from onechat.collaboration import threads as t, keys, channel_policy

LIMIT=100

def eligible(source,user):
    if not t.enabled() or not t.registered(user):
        return False
    ident=t.identity(user)
    if not ident:
        return False
    row=frappe.db.get_value(t.ACTIVITY,source,["thread","kind","actor_identity","activity_seq"],as_dict=True)
    if not row or row.kind!="Message" or row.actor_identity==ident:
        return False
    if not channel_policy.eligible(frappe.get_doc(t.THREAD,row.thread),user):
        return False
    m=frappe.db.get_value(t.MEMBER,keys.member_key(row.thread,ident),
        ["active","joined_seq","read_seq","muted"],as_dict=True)
    return bool(m and m.active and not m.muted and row.activity_seq>max(m.joined_seq or 0,m.read_seq or 0))

def publish(doc,row):
    """Call only on new message insertion, after thread lock and authorization."""
    try:
        for member in t.member_rows(doc.name,lock=True):
            user=frappe.db.get_value(t.IDENTITY,member.identity,"user")
            if user and eligible(row.name,user):
                frappe.publish_realtime("onechat_internal_message",{},user=user,after_commit=True)
        from onechat.workspace.push_outbox import enqueue
        enqueue("internal_message",row.name)
    except Exception:
        # Advisory delivery must not roll back a message.
        return

@frappe.whitelist(methods=["POST"])
def pending():
    user=t.actor()
    ident=t.identity(user)
    if not ident:
        return {"rows":[],"limited":False}
    # Only current, unread incoming messages in nonmuted threads. Reading
    # acknowledges internal messages; external pending-reply policy is separate.
    restriction, params = channel_policy.scope(user)
    rows=frappe.db.sql("""
        select m.thread,max(a.activity_seq) as sequence
        from `tabOneChat Thread Member` m
        join `tabOneChat Thread` th on th.name=m.thread
        join `tabOneChat Thread Activity` a on a.thread=m.thread
        where m.identity=%s and m.active=1 and coalesce(m.muted,0)=0
        and a.activity_seq>greatest(m.joined_seq,m.read_seq)
        and a.kind='Message' and a.actor_identity!=m.identity
        """+restriction+"""
        group by m.thread order by max(a.creation) desc,m.thread asc limit 101
        """,(ident,*params),as_dict=True)
    return {"rows":rows[:LIMIT],"limited":len(rows)>LIMIT}
