"""Scoped communication readiness and authenticated round-trip test.

No provider sends, no private messages, no secrets or infrastructure addresses.
Redis reachability alone does not establish actual browser event delivery.
"""
import re

import frappe

EVENT = "onechat_device_probe"
NONCE = re.compile(r"[a-f0-9]{32}\Z")


@frappe.whitelist(methods=["POST"])
def probe(nonce: str):
    from onechat.workspace.session import require_app_user
    require_app_user()
    if not isinstance(nonce, str) or not NONCE.fullmatch(nonce):
        frappe.throw("Invalid device probe.")
    # The test must return to the same authenticated user's room.
    # No site-wide broadcast or caller-selected recipient.
    frappe.publish_realtime(EVENT, {"nonce": nonce},
                            user=frappe.session.user, after_commit=False)
    return {"accepted": True}


def infrastructure():
    from frappe.utils.background_jobs import get_redis_connection_without_auth
    result = {"redis": "unavailable", "realtime_subscriber": "unknown"}
    try:
        redis = get_redis_connection_without_auth()
        if redis.ping():
            result["redis"] = "reachable"
            counts = redis.pubsub_numsub("events")
            result["realtime_subscriber"] = "present" if counts and counts[0][1] else "absent"
    except Exception:
        pass
    return result


@frappe.whitelist(methods=["GET", "POST"])
def status():
    from onechat.workspace.session import require_app_user
    require_app_user()
    return {**infrastructure(), "background_push": "not_configured"}
