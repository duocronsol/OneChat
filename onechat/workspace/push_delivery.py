"""Fixed generic payloads, no customer content or arbitrary destination."""
import hashlib
import json
import re

import frappe
import requests
from onechat.workspace import push_devices, push_identity
from onechat.workspace.push_validation import endpoint_id


class DirectPushSession(requests.Session):
    def __init__(self):
        super().__init__()
        self.trust_env = False

    def request(self, method, url, **kwargs):
        endpoint_id(url)
        kwargs["allow_redirects"] = False
        kwargs["timeout"] = (4, 6)
        return super().request(method, url, **kwargs)


def send(subscription, kind, ttl):
    if kind not in ('test', 'call', 'message') or not 1 <= ttl <= 300:
        return 'not_ready'
    from pywebpush import webpush, WebPushException
    from frappe.utils import get_url
    subject = get_url().rstrip("/")
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+", subject):
        return "not_ready"
    try:
        with DirectPushSession() as session:
            response = webpush(subscription_info=subscription,
                data=json.dumps({"version": 1, "kind": kind}),
                vapid_private_key=push_identity.signing_key(),
                vapid_claims={"sub": subject}, ttl=ttl,
                headers={"Urgency": "high" if kind == "call" else "normal"}, requests_session=session,
                timeout=6, verbose=False)
            return "accepted" if response.status_code in (200, 201, 202) else "failed"
    except WebPushException as exc:
        code = getattr(exc.response, "status_code", None)
        return "expired" if code in (404, 410) else "failed"
    except Exception:
        return "unknown"


def send_test(subscription):
    return send(subscription, "test", 60)


@frappe.whitelist(methods=["POST"])
def test(device_id):
    push_devices.guard()
    # One deliberate test per agent per 30s; no arbitrary payload or recipient.
    key = "onechat-push-test:" + hashlib.sha256(
        (frappe.local.site + ":" + frappe.session.user).encode()).hexdigest()
    if not frappe.cache().set(key, 1, nx=True, ex=30):
        return {"state": "rate_limited"}
    try:
        subscription = push_devices.subscription_for(device_id)
    except Exception:
        return {"state": "not_ready"}
    if not subscription:
        return {"state": "not_ready"}
    state = send_test(subscription)
    if state == "expired":
        push_devices.revoke(device_id)
    return {"state": state}
