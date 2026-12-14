"""Unprivileged install/migrate preflight. No provider actions or root commands."""
import frappe


def check():
    from onechat.calling.settings import media_configuration, probe_media, probe_media_negotiation
    from frappe.utils import cint
    configuration = media_configuration()
    configured = configuration == "configured"
    authenticated = probe_media() if configured else False
    return {
        "schema": bool(frappe.db.has_column("OneChat Account","voice_enabled")
            and frappe.db.has_column("OneChat Account","voice_flow")),
        "media_configured":configured,
        "media_configuration":configuration,
        "media_authenticated":authenticated,
        "media_negotiated":probe_media_negotiation() if authenticated else False,
        "emergency_stop":bool(cint(frappe.conf.get("onechat_voice_emergency_stop"))),
    }


def after_sync():
    try:
        from onechat.workspace.mobile_oauth import ensure as ensure_mobile_oauth
        if not ensure_mobile_oauth():
            print("OneChat Mobile: public client provisioning unavailable; check OAuth configuration.")
    except Exception:
        print("OneChat Mobile: public client provisioning unavailable.")

    try:
        from onechat.calling.extensions import ensure_all
        ensure_all()
    except Exception:
        print('OneChat extensions: allocation incomplete; check deployment diagnostics.')

    try:
        from onechat.workspace.push_identity import ensure
        if not ensure():
            print('OneChat Web Push: identity schema not ready.')
    except Exception:
        print('OneChat Web Push: identity provisioning unavailable.')

    # Fresh installs may mark historical patches complete without executing them.
    from onechat.patches.add_reply_reminder_index import execute as ensure_reply_index
    try:
        if not ensure_reply_index():
            print('OneChat Inbox: reply lookup schema not ready.')
    except Exception:
        print('OneChat Inbox: reply lookup index unavailable; check migration diagnostics.')

    try:
        from onechat.workspace.communication_health import infrastructure
        state = infrastructure()
        if state['redis'] != 'reachable' or state['realtime_subscriber'] != 'present':
            print('OneChat realtime: Redis or Socket.IO subscriber not ready; verify the deployment.')
    except Exception:
        print('OneChat realtime: infrastructure preflight unavailable.')

    # Messaging-only installations must still install/migrate normally.
    # Service installation and privilege-bearing configuration are deployment
    # responsibilities, never executed by a Frappe request or migration.
    try:
        result = check()
        if not result["media_authenticated"]:
            print("OneChat calling: media service authentication not ready; account activation remains gated.")
        elif not result["media_negotiated"]:
            print("OneChat calling: local WebRTC negotiation not ready; check deployment network permissions and ICE.")
    except Exception:
        print("OneChat calling: deployment preflight unavailable; check account calling readiness.")

    # A host administrator provisions the shared service once. Install/migrate
    # discovers it without running privileged commands or copying credentials.
    try:
        from onechat.calling.managed_relay import current
        relay=current()
        print("OneChat internal relay: " + relay["source"] + " (see internal calling readiness).")
    except Exception:
        print("OneChat internal relay: readiness unavailable.")


def internal_relay_preflight():
    """Trusted bench execute diagnostic; never returns secrets or URLs."""
    from onechat.calling.managed_relay import current
    from onechat.calling.turn import relay_configured
    from onechat.calling.internal_readiness import SESSION_FIELDS
    from frappe.utils import cint
    relay=current()
    return {
        "source":relay["source"],
        "configured":relay_configured(relay["turn"],relay["secret"]),
        "schema":bool(frappe.db.table_exists("OneChat Call Session") and
            all(frappe.db.has_column("OneChat Call Session",f) for f in SESSION_FIELDS)),
        "emergency_stop":bool(cint(frappe.conf.get("onechat_voice_emergency_stop"))),
    }
