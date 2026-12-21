"""Explicit, forward-only, per-account release boundary for DM text mirroring.

Site administrators request a pilot in policy. A deployer must separately
record provider approval and the exact policy revision and site-local
activation time. A changed policy or new activation requires fresh consent;
no previously stored DM history is exported.
"""
from datetime import datetime
import re
import frappe
from frappe.utils import now_datetime, get_datetime

def config():
    try:return frappe.conf
    except RuntimeError:return {}

def enabled():
    try:
        c=config()
        return c.get("onechat_mirror_delivery_enabled") in (True,1) and isinstance(c.get("onechat_mirror_release"),dict) and bool(c.get("onechat_mirror_release"))
    except RuntimeError:return False

def approved(account):
    values=config().get("onechat_mirror_approved_accounts")
    return isinstance(values,list) and account in values

def activation(account,revision,now=None):
    if not enabled() or not approved(account):return None
    spec=config()["onechat_mirror_release"].get(account)
    if not isinstance(spec,dict) or set(spec)!={"not_before","policy_revision"} or type(spec["policy_revision"]) is not int or spec["policy_revision"]!=revision:return None
    value=spec["not_before"]
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}",value):return None
    try:boundary=datetime.strptime(value,"%Y-%m-%d %H:%M:%S")
    except ValueError:return None
    return boundary if boundary<=(now or now_datetime()) else None

def boundary(account,*,lock=False):
    if not enabled() or not approved(account):return None
    from onechat.collaboration import communication_policy
    value,rev=communication_policy.read(lock=lock)
    if not value["mirror_requested"] or account not in value["mirror_accounts"]:return None
    return activation(account,rev)

def fresh(stamp,boundary):
    if not stamp or not boundary:return False
    try:return get_datetime(stamp)>boundary
    except (ValueError,TypeError):return False
