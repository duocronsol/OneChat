"""Per-agent acknowledgement of missed calls, separate from chat receipts."""
import hashlib
import json

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, now_datetime

DOCTYPE = "OneChat Call Review"
DAYS = 30


def key(user, name):
    return hashlib.sha256(json.dumps([user,name],separators=(",",":")).encode()).hexdigest()


def cutoff():
    return add_to_date(now_datetime(), days=-DAYS)


def ready():
    return frappe.db.table_exists(DOCTYPE)


def visible_missed(doc):
    from onechat.calling.agent import visible
    from onechat.workspace import numbers
    return bool(doc and doc.status == "Missed" and doc.ended_at
        and get_datetime(doc.ended_at) >= cutoff() and doc.account not in numbers.hidden()
        and doc.queue_team not in numbers.hidden_teams() and visible(doc))


def is_unreviewed(doc, user=None):
    if doc.status != "Missed" or not doc.ended_at or not ready() or get_datetime(doc.ended_at) < cutoff():
        return False
    return not frappe.db.exists(DOCTYPE,key(user or frappe.session.user,doc.name))


@frappe.whitelist(methods=["POST"])
def acknowledge(name: str):
    from onechat.calling.agent import guard
    from onechat.calling.ledger import CALL
    guard()
    if not ready() or not isinstance(name,str) or not 1 <= len(name) <= 140:
        frappe.throw(_("Call review is unavailable."))
    row = frappe.db.get_value(CALL,name,["name","contact","account","status","queue_user","queue_team","ended_at"],as_dict=True)
    if not visible_missed(row):
        frappe.throw(_("Call is not available."),frappe.PermissionError)
    user=frappe.session.user
    receipt=key(user,name)
    if not frappe.db.exists(DOCTYPE,receipt):
        frappe.db.savepoint("onechat_call_review")
        try:
            frappe.get_doc({"doctype":DOCTYPE,"review_key":receipt,"user":user,
                "call":name,"reviewed_at":now_datetime()}).insert(ignore_permissions=True)
        except frappe.DuplicateEntryError:
            frappe.db.rollback(save_point="onechat_call_review")
    frappe.publish_realtime("onechat_call_activity",{},user=user,after_commit=True)
    return {"reviewed":True}


def cleanup():
    if not ready():return
    for name in frappe.get_all(DOCTYPE, filters={"reviewed_at":["<",add_to_date(now_datetime(),days=-60)]},
            pluck="name",limit_page_length=200):
        frappe.db.delete(DOCTYPE,{"name":name})


def pending_rows(contact, fields, limit):
    if not ready():
        return []
    from onechat.inbox.activity import scoped_calls
    from frappe.query_builder import Order
    from onechat.calling.agent import visible
    call, condition = scoped_calls()
    receipt = frappe.qb.DocType(DOCTYPE)
    rows = (frappe.qb.from_(call).left_join(receipt)
        .on((receipt.call == call.name) & (receipt.user == frappe.session.user))
        .select(*[call[field] for field in fields])
        .where(condition & (call.contact == contact) & (call.status == "Missed")
               & (call.ended_at >= cutoff()) & receipt.name.isnull())
        .orderby(call.creation, order=Order.desc)
        .limit(limit).run(as_dict=True))
    return [row for row in rows if visible(row)]
