"""Read-only, permission-scoped external phonebook. No outbound call capability."""
import frappe
from frappe import _
from frappe.query_builder.functions import IfNull
from frappe.utils import cint
from pypika.terms import ExistsCriterion

PAGE=40


@frappe.whitelist(methods=["POST"])
def external(search=None, start=0):
    from onechat.inbox import conversations, visibility
    from onechat.calling.extensions import guard
    guard()
    conversations.guard()
    if search is not None and (not isinstance(search,str) or len(search)>100):
        frappe.throw(_("Invalid search."))
    start=cint(start)
    if start<0 or start>100000:
        frappe.throw(_("Invalid cursor."))
    contact=frappe.qb.DocType("OneChat Contact")
    agent=frappe.qb.DocType("OneChat User")
    user=frappe.qb.DocType("User")
    # Explicit identity evidence only: an exact linked User or exact email
    # matching a registered agent account. Never guess by display name.
    from pypika import CustomFunction
    lower=CustomFunction("LOWER",["value"])
    linked=frappe.qb.DocType("OneChat Contact Link")
    direct=((contact.reference_doctype=="User")&(contact.reference_docname==agent.user))
    child=(frappe.qb.from_(linked).select(linked.name).where(
        (linked.parent==contact.name)&(linked.parenttype=="OneChat Contact")&
        (linked.link_doctype=="User")&(linked.link_name==agent.user)))
    identity=direct|ExistsCriterion(child)|((IfNull(contact.email,"")!="")&
        ((lower(contact.email)==lower(agent.user))|(lower(contact.email)==lower(user.email))))
    # ERPNext/HRMS is optional: only a verified Employee.user_id link is
    # sufficient evidence. No phone/name matching or unscoped ERP data.
    if frappe.db.table_exists("Employee") and frappe.db.has_column("Employee","user_id"):
        employee=frappe.qb.DocType("Employee")
        child_employee=(frappe.qb.from_(linked).select(linked.name).where(
            (linked.parent==contact.name)&(linked.parenttype=="OneChat Contact")&
            (linked.link_doctype=="Employee")&(linked.link_name==employee.name)))
        employee_link=(frappe.qb.from_(employee).select(employee.name).where(
            (employee.user_id==agent.user)&(((contact.reference_doctype=="Employee")&
            (contact.reference_docname==employee.name))|ExistsCriterion(child_employee))))
        identity=identity|ExistsCriterion(employee_link)
    internal=(frappe.qb.from_(agent).inner_join(user).on(agent.user==user.name)
        .select(agent.name).where((agent.enabled==1)&(user.enabled==1)&identity))
    allowed=frappe.get_list("OneChat Contact",fields=["name"],filters={"disable":0},
        order_by="name asc",limit_page_length=0,run=False)
    query=(frappe.qb.from_(contact).select(contact.name,contact.contact_name,contact.mobile_no,
        contact.channel,contact.instagram_username)
        .where((contact.disable==0)&contact.name.isin(allowed)&~ExistsCriterion(internal)))
    scope=visibility.shown(contact)
    if scope is not None:
        query=query.where(scope)
    if search and search.strip():
        # Parameterized QueryBuilder value, not string-built SQL.
        pattern="%"+search.strip()+"%"
        query=query.where(contact.contact_name.like(pattern)|contact.mobile_no.like(pattern)|
            contact.instagram_username.like(pattern))
    rows=query.orderby(contact.contact_name).orderby(contact.name).offset(start).limit(PAGE+1).run(as_dict=True)
    return {"rows":[{"name":r.name,"label":r.contact_name or r.mobile_no or r.instagram_username or r.name,
        "number":r.mobile_no,"channel":r.channel or "WhatsApp","username":r.instagram_username,
        "calling_ready":False} for r in rows[:PAGE]],"next":start+PAGE if len(rows)>PAGE else None}
