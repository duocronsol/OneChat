"""Opt-in strict handset routing and exact-queue browser fallback.

A saved preference alone does not change ordinary call admission. A fallback
grant applies to one queue offer, agent, account, policy and endpoint revision.
No provider request is made here.
"""
import frappe
from onechat.collaboration.keys import digest

FIELD="mobile_fallback_key"

def enabled(account):
    if frappe.conf.get("onechat_mobile_whatsapp_only_pilot") is not True:return False
    from onechat.calling import mobile_runtime
    return mobile_runtime.enabled(account) and frappe.db.has_column("OneChat Voice Call",FIELD)

def strict(doc):
    user=getattr(doc,"queue_user",None)
    if getattr(doc,"status",None)!="Queued" or not user or not getattr(doc,"prepared",False) or not getattr(doc,"provider_accepted",False) or not getattr(doc,"queue_since",None) or not enabled(doc.account):
        return None
    from onechat.collaboration import communication_policy as policy,endpoint_registry as endpoints
    value,rev=policy.read()
    row=frappe.db.get_value(endpoints.DOCTYPE,endpoints.key(user,doc.account),["call_preference","revision"],as_dict=True) if frappe.db.table_exists(endpoints.DOCTYPE) else None
    if policy.requested_mode(value,(row.call_preference or "inherit") if row else "inherit")!="whatsapp_only":return None
    return (digest("mobile-fallback:v1",doc.name,doc.account,user,str(doc.queue_since),str(doc.answer_deadline),rev,int(row.revision or 0) if row else 0),value["allow_system_fallback"])

def fallback_granted(doc,policy=None):
    decision=policy if policy is not None else strict(doc)
    return bool(decision and decision[1] is True and getattr(doc,FIELD,None)==decision[0])

def legacy_allowed(doc):
    decision=strict(doc)
    return decision is None or fallback_granted(doc,decision)

def grant_fallback(name,user,expected):
    """Worker-only; fresh locked scope after a failed preflight, no private leg."""
    from onechat.calling import ledger,reservations,mobile_race_store as store
    from frappe.utils import now_datetime
    if not expected or expected[1] is not True:return False
    frappe.db.rollback()
    reservations.lock_user(user)
    doc=ledger.lock(name)
    if not doc or doc.queue_user!=user or doc.agent or not reservations.is_waiting(doc,now_datetime()) or strict(doc)!=expected or frappe.db.exists(store.DOCTYPE,name):
        frappe.db.rollback();return False
    from onechat.calling.direct_agent import eligible
    if not eligible(doc,user):
        frappe.db.rollback();return False
    doc.set(FIELD,expected[0]);doc.save(ignore_permissions=True)
    frappe.publish_realtime("onechat_voice_incoming",{},user=user,after_commit=True)
    frappe.db.commit()
    return True
