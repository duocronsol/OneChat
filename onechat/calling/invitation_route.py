"""Explicit opt-in routing of correlated invitations into a published voice flow.

Pin a digest of the complete reachable compiled graph at invite time. Revalidate
at call time. If a publication, account or permission changes, keep normal
inbound routing instead of executing a stale or unverified destination.
"""
import hashlib
import json
from onechat.calling.graph import GraphError, identifier

MAX_SNAPSHOT_BYTES = 512 * 1024


def enabled_for(account):
    from onechat.calling.settings import feature
    from onechat.calling.invitation_tracking import enabled_for as correlated
    from onechat.calling.invite import enabled_for as cta
    return feature(account,"voice_invitation_route") and correlated(account) and cta(account)


def fingerprint(graphs):
    try:
        raw = json.dumps(graphs, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    except (ValueError, TypeError, RecursionError) as exc:
        raise GraphError("Invalid destination snapshot.") from exc
    if len(raw) > MAX_SNAPSHOT_BYTES:
        raise GraphError("Destination voice snapshot is too large.")
    return hashlib.sha256(raw).hexdigest()


def authorized(account, contact, flows, user, issue=None):
    from onechat.calling.unified import split_ref
    from onechat.inbox import accounts, visibility
    from onechat.workspace import numbers
    from onechat.workspace.session import can_read, can_use_app
    base = bool(user and user not in ("Administrator", "Guest") and can_use_app(user)
        and accounts.can_use(account, user) and account not in numbers.hidden(user)
        and all(can_read(*split_ref(ref), user=user) for ref in flows))
    if not base:
        return False
    if issue:
        import frappe
        from onechat.inbox import issue_store as store
        row = frappe.db.get_value(store.ISSUE, {"name": issue, "contact": contact, "whatsapp_account": account,
            "issue_access_state": "Verified", "status": ["in", ["Open", "Pending"]]}, store.FIELDS, as_dict=True)
        return bool(row and store.allowed(row, user) and can_read(store.ISSUE, issue, user))
    return bool(visibility.can_see(contact, user) and can_read("OneChat Contact", contact, user))


def current_user():
    from onechat.automation.run_as import automation_user
    return automation_user()


def freeze(account, target, contact, issue=None):
    import frappe
    from onechat.calling.ivr import snapshot
    from onechat.calling.unified import native_ref
    if not identifier(target) or not enabled_for(account):
        raise GraphError("Invitation routing is unavailable.")
    root = native_ref(target)
    flows = snapshot(account, root)
    user = current_user()
    if user != frappe.session.user or not authorized(account, contact, flows, user, issue):
        raise GraphError("Destination voice flow is not permitted.")
    version = int(flows[root].get("published_version") or 0)
    if not version:
        raise GraphError("Publish the destination voice flow first.")
    return {"target_flow":target,"target_version":version,"target_digest":fingerprint(flows),"target_user":user}


def resolve(call):
    """Called under call-row lock after authenticated offer attribution."""
    import frappe
    from frappe.utils import get_datetime, now_datetime
    from onechat.calling.invitation_tracking import DOCTYPE
    from onechat.calling.ivr import snapshot
    from onechat.calling.ledger import exact_contact
    from onechat.calling.unified import native_ref
    invitation = getattr(call, "call_invitation", None)
    if not isinstance(invitation, str) or not invitation or not enabled_for(call.account):
        return None
    row = frappe.db.get_value(DOCTYPE, invitation, ["account","contact","voice_call","status",
        "expires_at","target_flow","target_version","target_digest","target_user","issue_conversation"], as_dict=True)
    if (not row or not row.target_flow or row.status != "Claimed" or row.voice_call != call.name
        or row.account != call.account or row.contact != call.contact
        or not row.expires_at or get_datetime(row.expires_at) <= now_datetime()
        or exact_contact(call.account, call.peer) != call.contact):
        return None
    try:
        root = native_ref(row.target_flow)
        flows = snapshot(call.account, root)
        if int(flows[root].get("published_version") or 0) != int(row.target_version or 0):
            return None
        if fingerprint(flows) != row.target_digest:
            return None
        user = current_user()
        issue = getattr(row, "issue_conversation", None)
        if issue and getattr(call, "conversation", None) != issue:
            return None
        if user != row.target_user or not authorized(call.account, call.contact, flows, user, issue):
            return None
    except (ValueError, TypeError, KeyError, RecursionError, frappe.PermissionError):
        # Inactive, republished, unauthorized or invalid destinations cannot
        # redirect an ordinary call. Do not leak provider/graph details.
        return None
    return root, flows
