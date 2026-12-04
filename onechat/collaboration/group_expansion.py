"""Permission-bound DM expansion. Never copy the old DM or change its roster.

Exact-roster private groups are candidates, not implicit identity of a named
channel. The caller explicitly selects an existing group or a new group.
"""
import frappe
from frappe import _
from onechat.collaboration import threads as t, keys, activity

def participants(thread,user,added):
    if isinstance(added,str):
        try:added=frappe.parse_json(added)
        except (ValueError,TypeError):t.deny()
    if not isinstance(added,list) or not 1<=len(added)<=30 or not all(isinstance(u,str) for u in added):
        t.deny()
    doc,ident,_=t.access(thread,user)
    if doc.kind!="DM":
        t.deny()
    existing=[r["user"] for r in t.describe(doc,ident)["members"]]
    if len(existing)!=2 or user not in existing or set(added)&set(existing):
        t.deny()
    if len(added)!=len(set(added)) or not all(t.registered(u) for u in added):
        t.deny()
    return sorted(set(existing+added)-{user})

@frappe.whitelist(methods=["POST"])
def candidates(thread:str,added):
    user=t.actor()
    roster=participants(thread,user,added)
    rows=[]
    for name in t.exact_groups(user,roster):
        doc,ident,_=t.access(name,user)
        rows.append(t.describe(doc,ident))
    return {"rows":rows}

@frappe.whitelist(methods=["POST"])
def expand(thread:str,added,nonce:str,title="",existing=None):
    user=t.actor()
    roster=participants(thread,user,added)
    if not isinstance(nonce,str) or not keys.NONCE.fullmatch(nonce):
        frappe.throw(_("Invalid request."))
    # User locks before thread locks, matching group and call creation.
    identities=t.lock_identities([user,*roster])
    if participants(thread,user,added)!=roster:
        t.deny()
    if existing:
        doc,ident,_=t.access(existing,user,lock=True)
        if doc.kind!="Group" or {m.identity for m in t.member_rows(existing,lock=True)}!=set(identities.values()):
            t.deny()
        return t.describe(doc,ident)
    name=t.create_group(user,roster,title,"Group",nonce)
    doc,ident,_=t.access(name,user,lock=True)
    if {m.identity for m in t.member_rows(name,lock=True)}!=set(identities.values()):
        t.deny()
    activity.invalidate(doc)
    return t.describe(doc,ident)
