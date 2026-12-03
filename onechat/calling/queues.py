"""Bounded voice queues. Host provisioning owns worker lifecycle.

The dedicated mode is an explicit per-site deployment setting. Frappe's
common worker registry and dedicated consumers must exist before enabling it.
Do not silently divert a provisioned voice site to a congested generic queue.
"""
import frappe
from frappe.utils import cint

PREPARE = "onechat_voice_prepare"
IVR = "onechat_voice_ivr"
TIMEOUTS = {PREPARE: 60, IVR: 240}


def dedicated():
    return bool(cint(frappe.conf.get("onechat_voice_dedicated_queues")))


def prepare_queue():
    return PREPARE if dedicated() else "short"


def ivr_queue():
    return IVR if dedicated() else "long"


def enqueue_prepare(name):
    # Only a durable call key crosses the queue, never media SDP.
    return frappe.enqueue("onechat.calling.ledger.prepare", name=name,
        enqueue_after_commit=True, queue=prepare_queue(), timeout=45, at_front=True)


def enqueue_ivr(name):
    return frappe.enqueue("onechat.calling.ivr.run", name=name,
        enqueue_after_commit=True, queue=ivr_queue(), timeout=210, at_front=True)


def worker_health():
    from frappe.utils.background_jobs import get_queue, get_workers
    result = {}
    for key, queue in (("prepare", prepare_queue()), ("ivr", ivr_queue())):
        try:
            q = get_queue(queue)
            workers = get_workers(queue=q)
            result[key] = {"queue":queue, "workers":len(workers), "pending":q.count}
        except Exception:
            result[key] = {"queue":queue, "workers":0, "pending":None}
    return result
