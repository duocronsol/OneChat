"""Read-only explicit-link candidate review; not verified endpoint ownership."""
from dataclasses import dataclass
from collections import defaultdict


@dataclass(frozen=True)
class Evidence:
    user: str
    kind: str


def summarize(evidence):
    candidates=defaultdict(set)
    for e in evidence:
        if e.user and e.kind in ("linked_user","linked_employee"):
            candidates[e.user].add(e.kind)
    return {"state":"conflict" if len(candidates)>1 else "candidate" if candidates else "unclassified",
            "candidates":[{"user":u,"evidence":sorted(v)} for u,v in sorted(candidates.items())],
            "verified":False}


def preview(contact):
    """Explicitly invoked by an admin for one permission-visible contact.
    No phone, provider credential, message body, native thread or history.
    Never changes contact ownership, classification, or flow routing.
    """
    import frappe
    from frappe import _
    from onechat.workspace.session import require_admin,require_read
    from onechat.inbox import visibility
    from onechat.calling.direct_agent import registered
    require_admin()
    if not isinstance(contact,str) or not contact or len(contact)>140:
        frappe.throw(_("Invalid contact."))
    require_read("OneChat Contact",contact)
    visibility.check(contact)
    c=frappe.qb.DocType("OneChat Contact")
    q=frappe.qb.from_(c).select(c.name,c.reference_doctype,c.reference_docname).where(c.name==contact)
    scope=visibility.shown(c)
    if scope is not None:q=q.where(scope)
    rows=q.limit(1).run(as_dict=True)
    if not rows:
        frappe.throw(_("Conversation is not available."),frappe.PermissionError)
    row=rows[0]
    links=[(row.reference_doctype,row.reference_docname)]
    links += [(r.link_doctype,r.link_name) for r in frappe.get_all("OneChat Contact Link",
        filters={"parent":contact,"parenttype":"OneChat Contact","link_doctype":["in",["User","Employee"]]},
        fields=["link_doctype","link_name"],limit_page_length=101)]
    if len(links)>101:
        frappe.throw(_("Too many identity links to review safely."))
    evidence=[]
    for kind,name in set(links):
        if kind=="User" and name and registered(name):
            evidence.append(Evidence(name,"linked_user"))
        elif kind=="Employee" and name and frappe.db.table_exists("Employee") and frappe.db.has_column("Employee","user_id"):
            # A candidate only; respect the reviewer's ERP record permission.
            if not frappe.has_permission("Employee","read",doc=name):continue
            user=frappe.db.get_value("Employee",name,"user_id")
            if user and registered(user):evidence.append(Evidence(user,"linked_employee"))
    return summarize(evidence)


# Decorate at import for Frappe, while leaving pure test imports usable.
try:
    import frappe
except ImportError:
    frappe=None
if frappe is not None:
    preview=frappe.whitelist(methods=["POST"])(preview)
