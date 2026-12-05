"""Internal voice readiness; never disclose relay secrets or network addresses."""
import frappe
from frappe.utils import cint
from frappe.rate_limiter import rate_limit

SESSION_FIELDS=("caller_claim","callee_claim","caller_seen","callee_seen","caller_media","callee_media","caller_held","callee_held","hold_revision")


def checks(user):
    from onechat.calling import extensions, internal_sessions, turn
    from onechat.collaboration import threads
    from onechat.calling.managed_relay import current
    relay=current()
    schema=bool(frappe.db.table_exists(internal_sessions.DOCTYPE)
        and all(frappe.db.has_column(internal_sessions.DOCTYPE,f) for f in SESSION_FIELDS)
        and frappe.db.table_exists(extensions.DOCTYPE) and frappe.db.has_column(extensions.DOCTYPE,"internal_dnd"))
    registered=bool(internal_sessions._registered(user))
    extension=bool(registered and frappe.db.table_exists(extensions.DOCTYPE)
        and frappe.db.get_value(extensions.DOCTYPE,user,"extension"))
    return {
        "collaboration":bool(threads.enabled()),
        "session_schema":schema,
        "relay_configured":turn.relay_configured(relay["turn"],relay["secret"]),
        "activation":bool(cint(frappe.conf.get("onechat_internal_voice_enabled"))),
        "emergency_stop":bool(cint(frappe.conf.get("onechat_voice_emergency_stop"))),
        "registered":registered,
        "extension":extension,
    }


def reason(state):
    # A stable machine-readable reason is sufficient for the agent UI.
    if state["emergency_stop"]: return "paused"
    if not state["registered"]: return "agent_required"
    if not state["collaboration"]: return "collaboration_disabled"
    if not state["session_schema"]: return "schema_pending"
    if not state["relay_configured"]: return "relay_missing"
    if not state["activation"]: return "activation_pending"
    if not state["extension"]: return "extension_missing"
    return "ready"


def status_for(user,details=False):
    state=checks(user)
    code=reason(state)
    from onechat.calling.managed_relay import current
    return {"enabled":code=="ready","reason":code,**({"checks":state,"relay_source":current()["source"]} if details else {})}


@frappe.whitelist(methods=["POST"])
def status():
    from onechat.workspace.session import require_app_user,is_admin
    require_app_user()
    user=frappe.session.user
    return status_for(user,details=is_admin(user))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=3,seconds=60,ip_based=False,user_based=True)
def relay_probe():
    """Administrator-only bounded allocation diagnostic; never starts a call."""
    from onechat.workspace.session import require_admin
    from onechat.calling import turn
    require_admin()
    if cint(frappe.conf.get("onechat_voice_emergency_stop")):
        return {"state":"paused","ice_servers":[]}
    from onechat.calling.managed_relay import current
    relay=current()
    servers=turn.probe_servers(relay["turn"],relay["secret"],str(frappe.local.site)+":"+frappe.session.user)
    return {"state":"configured" if servers else "relay_missing","ice_servers":servers}
