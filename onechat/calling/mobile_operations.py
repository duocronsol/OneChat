"""Account-scoped aggregate operations snapshot. No provider or call writes."""
import frappe
from onechat.calling import mobile_runtime as runtime,mobile_provider as provider,mobile_race_store as store,mobile_route_policy as routing
from onechat.calling import mobile_executor as executor,mobile_race

LEG_STATES=("Reserved","Preparing","Dispatching","Dialing","Ringing","Connecting","Ending","Unknown","Closed")

def counts(table,field,states,account):
    # Fixed internal identifiers only. Never return per-leg identifiers.
    if (table,field,states) not in ((store.DOCTYPE,"phase",mobile_race.PHASES),(provider.DOCTYPE,"status",LEG_STATES)):
        raise ValueError("Unsupported aggregate")
    if not frappe.db.table_exists(table):return {}
    result=frappe.db.sql(f"select `{field}`, count(*) from `tab{table}` where account=%s group by `{field}`",(account,))
    return {state:int(count) for state,count in result if state in states}

def workers(queue):
    try:
        from frappe.utils.background_jobs import get_queue,get_workers
        return len(get_workers(queue=get_queue(queue)))
    except Exception:return None

@frappe.whitelist(methods=["POST"])
def summary(account):
    from onechat.calling.settings import guard
    guard(account)
    configured=runtime.configured()
    approved=provider.enabled(account)
    schema=provider.ready()
    queues={"arbitration":workers(runtime.QUEUE),"dispatch":workers(runtime.DISPATCH_QUEUE)}
    # Query local signed capabilities only when the account pilot is configured.
    media=executor.available() if configured and approved else False
    races=counts(store.DOCTYPE,"phase",mobile_race.PHASES,account)
    legs=counts(provider.DOCTYPE,"status",LEG_STATES,account)
    return {"account":account,"schema":schema,"runtime_configured":configured,
        "account_gate_configured":approved,"whatsapp_only_gate":routing.enabled(account),
        "media_capability":media,"workers":queues,"race_counts":races,"leg_counts":legs,
        "unresolved":legs.get("Ending",0)+legs.get("Unknown",0),
        "live_acceptance_confirmed":False}
