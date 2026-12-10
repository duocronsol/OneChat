"""Owner-only projection and termination of a confirmed handset call.

No personal number, candidate/provider ID, SDP, digest or authorization
booleans cross the UI boundary. Browser audio remains owned by the handset.
"""
import frappe
from frappe.utils import now_datetime,get_datetime
from onechat.calling import mobile_race_store as store,mobile_provider as provider,ledger

def projection(doc,state,current,user,now):
    from onechat.calling.agent import visible,public
    from onechat.calling.route_access import chat_access
    if not current or doc.agent!=user or current.agent!=user or current.account!=doc.account or str(current.phone_id)!=doc.phone_id or current.call_id!=doc.media_call_id:
        return None
    if current.status!="Connected" or not visible(current,user):return None
    # No optimistic connected state after a failed health refresh.
    if state.phase=="active" and state.active=="whatsapp":
        fresh=bool(current.agent_seen_at and 0<=(now-get_datetime(current.agent_seen_at)).total_seconds()<90)
        result={"name":current.name,"contact":current.contact if chat_access(current,user) else None,"account":current.account,
            "status":"Connected" if fresh else "Unconfirmed","started_at":current.first_agent_at or current.started_at}
        if frappe.conf.get("onechat_mobile_active_return_pilot") is True:
            from onechat.calling.mobile_return import eligible,pending
            result.update(can_return=eligible(doc,state,current,user),returning=pending(doc))
        return result
    if state.phase=="closing" and not current.agent_device_digest:
        return {"name":current.name,"contact":current.contact if chat_access(current,user) else None,"account":current.account,
            "status":"Ending","started_at":current.first_agent_at or current.started_at}
    return None

def rows(user):
    if not store.ready() or not provider.ready():return []
    output=[]
    for name in frappe.get_all(store.DOCTYPE,filters={"agent":user,"phase":["in",["active","closing"]]},pluck="name",limit_page_length=2):
        doc=frappe.get_doc(store.DOCTYPE,name)
        try:state=store.decode(doc.state_json)
        except (TypeError,ValueError):continue
        current=frappe.db.get_value(ledger.CALL,name,["name","agent","account","phone_id","call_id","status","contact","queue_team","queue_user","agent_seen_at","agent_device_digest","first_agent_at","started_at"],as_dict=True)
        row=projection(doc,state,current,user,now_datetime())
        if row:output.append(row)
    return output

@frappe.whitelist(methods=["GET"])
def current():
    from onechat.workspace.session import require_app_user
    require_app_user()
    return {"rows":rows(frappe.session.user)}

@frappe.whitelist(methods=["POST"])
def end(name,confirm):
    from onechat.workspace.session import require_app_user
    from onechat.calling.agent import require_visible
    from onechat.calling.mobile_runtime import wake
    require_app_user()
    if confirm!="END":store.deny()
    user=frappe.session.user
    doc,state,_=store.locked(name,user)
    current=ledger.lock(name)
    if not current or current.agent!=user or current.account!=doc.account or current.call_id!=doc.media_call_id or str(current.phone_id)!=doc.phone_id:
        store.deny()
    require_visible(current)
    if getattr(doc,"return_json",None):store.deny()
    if state.phase=="closing" and not current.agent_device_digest:return {"status":"Ending"}
    if state.phase!="active" or state.active!="whatsapp" or current.status!="Connected":store.deny()
    store.stage(name,user,state.epoch,state.revision,"close")
    wake(name)
    return {"status":"Ending"}
