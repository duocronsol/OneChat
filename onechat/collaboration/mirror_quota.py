"""Durable per-account UTC-day reservation on the delivery record itself.
Count attempts, not successful sends; never refund uncertainty. Lock the
account row to serialize reservations even across unrelated conversations.
"""
from datetime import datetime,timezone
import frappe
from onechat.collaboration import communication_policy as policy,mirror_delivery as ledger

def day():return datetime.now(timezone.utc).date().isoformat()

def reserve(account,name):
    if not ledger.ready() or not policy.ready() or not frappe.db.has_column(ledger.DOCTYPE,"quota_day"):return False
    # Called only after the worker owns the thread and delivery lock.
    frappe.db.sql("select name from `tabOneChat Account` where name=%s for update",(account,))
    value,_=policy.read()
    if not value["mirror_requested"] or account not in value["mirror_accounts"]:return False
    row=frappe.get_doc(ledger.DOCTYPE,name,for_update=True)
    if row.account!=account or row.state!="Planned":return False
    if row.quota_day:return False
    today=day()
    # Locking read uses current rows rather than a stale transaction snapshot.
    rows=frappe.db.sql("select name from `tabOneChat Mirror Delivery` where account=%s and quota_day=%s limit %s for update",(account,today,value["daily_limit"]))
    if len(rows)>=value["daily_limit"]:return False
    frappe.db.set_value(ledger.DOCTYPE,name,"quota_day",today,update_modified=False)
    return True
