"""Durable per-account UTC-day reservation on the delivery record itself.
Count attempts, not successful sends; never refund uncertainty. Lock the
account row to serialize reservations even across unrelated conversations.
"""
from datetime import datetime,timezone
import frappe
from onechat.collaboration import communication_policy as policy,mirror_delivery as ledger,keys

DOCTYPE="OneChat Mirror Quota"

def day():return datetime.now(timezone.utc).date().isoformat()

def reserve(account,name):
    if not ledger.ready() or not policy.ready() or not frappe.db.table_exists(DOCTYPE) or not frappe.db.has_column(ledger.DOCTYPE,"quota_day"):return False
    # Called only after the worker owns the thread and delivery lock.
    frappe.db.sql("select name from `tabOneChat Account` where name=%s for update",(account,))
    value,_=policy.read()
    if not value["mirror_requested"] or account not in value["mirror_accounts"]:return False
    row=frappe.get_doc(ledger.DOCTYPE,name,for_update=True)
    if row.account!=account or row.state!="Planned":return False
    if row.quota_day:return False
    today=day()
    # Separate quota row avoids locking another thread's delivery rows.
    name_key=keys.digest("onechat:mirror-quota:v1",account,today)
    counter=frappe.get_doc(DOCTYPE,name_key,for_update=True) if frappe.db.exists(DOCTYPE,name_key) else None
    if not counter:counter=frappe.get_doc(dict(doctype=DOCTYPE,quota_key=name_key,account=account,utc_day=today,reserved=0))
    if int(counter.reserved or 0)>=value["daily_limit"]:return False
    counter.reserved=int(counter.reserved or 0)+1
    counter.save(ignore_permissions=True)
    frappe.db.set_value(ledger.DOCTYPE,name,"quota_day",today,update_modified=False)
    return True
