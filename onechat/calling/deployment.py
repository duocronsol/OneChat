"""Unprivileged install/migrate preflight. No provider actions or root commands."""
import frappe


def check():
    from onechat.calling.settings import probe_media
    from frappe.utils import cint
    configured = bool(frappe.conf.get("onechat_voice_url")
        and len(str(frappe.conf.get("onechat_voice_secret") or "")) >= 32)
    return {
        "schema": bool(frappe.db.has_column("OneChat Account","voice_enabled")
            and frappe.db.has_column("OneChat Account","voice_flow")),
        "media_configured":configured,
        "media_authenticated":probe_media() if configured else False,
        "emergency_stop":bool(cint(frappe.conf.get("onechat_voice_emergency_stop"))),
    }


def after_sync():
    # Messaging-only installations must still install/migrate normally.
    # Service installation and privilege-bearing configuration are deployment
    # responsibilities, never executed by a Frappe request or migration.
    try:
        result = check()
        if not result["media_authenticated"]:
            print("OneChat calling: media service authentication not ready; account activation remains gated.")
    except Exception:
        print("OneChat calling: deployment preflight unavailable; check account calling readiness.")
