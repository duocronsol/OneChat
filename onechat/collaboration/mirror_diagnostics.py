"""Admin-only, metadata-only readiness and bounded abandoned-claim recovery.
No call or message initiation. No raw recipient identifiers or content.
"""
import frappe
from frappe import _
from frappe.utils import add_to_date,now_datetime
from onechat.workspace.session import require_admin
from onechat.collaboration import communication_policy as policy,mirror_delivery as ledger,mirror_quota as quota

@frappe.whitelist(methods=["POST"])
def status():
    require_admin()
    if not ledger.ready() or not policy.ready() or not frappe.db.table_exists(quota.DOCTYPE):
        return {"ready":False,"active":False,"rows":[]}
    value,_=policy.read()
    rows=[]
    for account in policy.account_options(frappe.session.user):
        counts={r.state:int(r.total) for r in frappe.db.sql(
            "select state,count(*) as total from `tabOneChat Mirror Delivery` where account=%s group by state",(account,),as_dict=True)}
        used=frappe.db.get_value(quota.DOCTYPE,{"account":account,"utc_day":quota.day()},"reserved") or 0
        rows.append(dict(account=account,requested=bool(value["mirror_requested"] and account in value["mirror_accounts"]),
            daily_limit=value["daily_limit"],reserved=int(used),counts=counts))
    return {"ready":True,"active":False,"rows":rows,
        "blockers":["Provider approval and live eligibility","Dispatch/revocation concurrency acceptance","Handset and media acceptance"]}

@frappe.whitelist(methods=["POST"])
def recover(account):
    require_admin()
    if not ledger.ready() or not policy.ready() or account not in policy.account_options(frappe.session.user):
        frappe.throw(_("Account unavailable."),frappe.PermissionError)
    # Maximum 50 rows per explicit action. A claim is marked Unknown, not
    # retried or refunded. No caller-supplied timestamps or provider IDs.
    names=frappe.get_all(ledger.DOCTYPE,filters={"account":account,"state":"Sending","claimed_at":["<=",add_to_date(now_datetime(),minutes=-10)]},pluck="name",order_by="claimed_at asc",limit_page_length=50)
    recovered=sum(bool(ledger.recover_abandoned(name)) for name in names)
    return {"recovered":recovered,"limit":50}
