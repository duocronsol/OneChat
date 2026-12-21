"""Admin-only, metadata-only readiness and bounded abandoned-claim recovery.
No call or message initiation. No raw recipient identifiers or content.
"""
import frappe
from frappe import _
from frappe.utils import add_to_date,now_datetime
from onechat.workspace.session import require_admin
from onechat.collaboration import communication_policy as policy,mirror_delivery as ledger,mirror_quota as quota,mirror_transport,mirror_release

@frappe.whitelist(methods=["POST"])
def status():
    require_admin()
    if not ledger.ready() or not policy.ready() or not frappe.db.table_exists(quota.DOCTYPE):
        return {"ready":False,"active":False,"rows":[]}
    value,revision=policy.read()
    rows=[]
    approved=frappe.conf.get("onechat_mirror_approved_accounts")
    runtime_requested=mirror_transport.enabled()
    for account in policy.account_options(frappe.session.user):
        counts={r.state:int(r.total) for r in frappe.db.sql(
            "select state,count(*) as total from `tabOneChat Mirror Delivery` where account=%s group by state",(account,),as_dict=True)}
        used=frappe.db.get_value(quota.DOCTYPE,{"account":account,"utc_day":quota.day()},"reserved") or 0
        requested=bool(value["mirror_requested"] and account in value["mirror_accounts"])
        approval_configured=isinstance(approved,list) and account in approved
        blockers=[]
        if not requested:blockers.append("policy_not_requested")
        if not approval_configured:blockers.append("provider_approval_not_configured")
        boundary=mirror_release.activation(account,revision) if runtime_requested and requested and approval_configured else None
        runtime_enabled=bool(boundary)
        if not runtime_enabled:blockers.append("delivery_release_closed")
        rows.append(dict(account=account,requested=requested,approval_configured=approval_configured,
            runtime_enabled=runtime_enabled,activation_at=str(boundary) if boundary else None,blockers=blockers,
            daily_limit=value["daily_limit"],reserved=int(used),counts=counts))
    return {"ready":True,"active":any(r["runtime_enabled"] for r in rows),"rows":rows,
        "blockers":["Approved provider account, matching policy revision and activation boundary are required.","Each DM also requires current consent, verified endpoints and a valid recipient messaging window."]}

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
