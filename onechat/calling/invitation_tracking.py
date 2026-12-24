"""Opt-in CTA correlation, not an automatic change of call routing.

Only an authenticated connect event carrying the exact opaque payload and
matching known contact/account may claim a previously sent invitation.
No caller digits, chat transcript, provider credentials or SDP are stored.
"""
import hashlib
import re
import secrets
import json
from onechat.calling.graph import GraphError

DOCTYPE = "OneChat Call Invitation"
PAYLOAD_RE = re.compile(r"ocj_[0-9a-f]{48}")


def enabled_for(account):
    from onechat.calling.settings import feature
    from onechat.calling.ledger import account_enabled
    return bool(account_enabled(account) and feature(account,"voice_correlation"))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def key(session, node):
    return digest(json.dumps([session, node], separators=(",", ":")))


def valid_payload(value):
    return isinstance(value, str) and bool(PAYLOAD_RE.fullmatch(value))


def begin(run, node, ttl, target=None, agent=None):
    """Create one invitation record per originating session/node, not per retry."""
    import frappe
    from frappe.utils import add_to_date, now_datetime
    if not run.session or not run.session.name or not run.contact or not run.session.whatsapp_account:
        raise GraphError("A persisted WhatsApp session is required.")
    account = run.session.whatsapp_account
    if not run.flow.get("is_active") or not run.flow.get("published_version"):
        raise GraphError("A published flow is required.")
    if not enabled_for(account):
        return None, None
    name = key(run.session.name, node)
    if frappe.db.exists(DOCTYPE, name):
        raise GraphError("A call invitation was already attempted at this step.")
    from onechat.calling.flow_invitation import session_issue, scoped_issue
    issue_name = session_issue(run)
    issue = scoped_issue(issue_name, run.contact, account, frappe.session.user) if issue_name else None
    route = {"issue_conversation": issue.name, "requested_by": frappe.session.user} if issue else {}
    if target:
        from onechat.calling.invitation_route import freeze
        route.update(freeze(account, target, run.contact, issue=issue.name) if issue else freeze(account, target, run.contact))
    if agent:
        from onechat.calling.direct_invitation import agent_allowed
        if issue:
            from onechat.calling.direct_invitation import recipient_allowed
            from onechat.inbox import issue_store as store
            permitted = (issue.assigned_to == agent and store.allowed(issue, agent)
                and recipient_allowed(account, run.contact, agent))
        else:
            permitted = agent_allowed(account, run.contact, agent)
        if target or not permitted:
            raise GraphError("Direct agent is not permitted.")
        route.update({"target_agent":agent,"requested_by":frappe.session.user})
    token = "ocj_" + secrets.token_hex(24)
    doc = frappe.get_doc({"doctype": DOCTYPE, "invitation_key":name,
        "payload_digest":digest(token), "account":account, "contact":run.contact,
        "origin_flow":run.flow.name, "origin_session":run.session.name, "origin_node":node,
        "origin_version":int(run.flow.get("published_version") or 0),
        "expires_at":add_to_date(now_datetime(), minutes=ttl), "status":"Preparing", **route})
    doc.flags.onechat_invitation_write = True
    # Unique key/digest provide the database-level duplicate boundary.
    doc.insert(ignore_permissions=True)
    return doc, token


def mark(doc, status, message=None):
    if not doc:
        return
    doc.flags.onechat_invitation_write = True
    doc.status = status
    if message:
        doc.message = message
    doc.save(ignore_permissions=True)


def claim(call, event):
    """Call row is locked by ledger.record. Lock invitation before claiming.
    
    A missing/invalid payload is deliberately an ordinary inbound call.
    No lookup by phone, fuzzy contact, or newest pending invitation. For
    a duplicate phone, only a sent manual issue invitation may bind the
    exact verified issue contact; never choose a contact heuristically.
    """
    import frappe
    from frappe.utils import get_datetime, now_datetime
    value = getattr(event, "cta_payload", "")
    if (not valid_payload(value) or not enabled_for(call.account)
        or event.direction != "USER_INITIATED" or event.event != "connect"
        or event.sdp_type != "offer" or event.peer != call.peer):
        return None
    from onechat.calling.ledger import exact_contact
    number = getattr(event, "caller_number", "") or call.peer
    exact = exact_contact(call.account, number)
    if not number or (exact and call.contact and exact != call.contact):
        return None
    found = frappe.db.sql("select name from `tabOneChat Call Invitation` where payload_digest=%s for update", (digest(value),))
    if not found:
        return None
    doc = frappe.get_doc(DOCTYPE, found[0][0], for_update=True)
    if not doc.message or doc.account != call.account or (call.contact and doc.contact != call.contact):
        return None
    issue = getattr(doc, "issue_conversation", None)
    unique = bool(exact and exact == call.contact == doc.contact)
    if not unique and (not issue or exact or not manual_issue_match(doc, call, number)):
        return None
    if issue:
        from onechat.inbox import issue_store as store
        row = frappe.db.get_value(store.ISSUE, issue, ["contact", "whatsapp_account", "issue_access_state"], as_dict=True)
        if (not row or row.issue_access_state != "Verified" or (row.contact, row.whatsapp_account) != (doc.contact, call.account)
            or not frappe.db.exists(store.MESSAGE, {"name": doc.message, "issue_conversation": issue,
                "whatsapp_contact": doc.contact, "whatsapp_account": call.account, "issue_route_state": "Linked"})):
            return None
    if doc.status == "Claimed":
        if doc.voice_call == call.name and issue:
            call.contact = doc.contact
            call.conversation = issue
        return doc.name if doc.voice_call == call.name else None
    if doc.status != "Invited" or get_datetime(doc.expires_at) <= now_datetime():
        return None
    doc.flags.onechat_invitation_write = True
    doc.status = "Claimed"
    doc.voice_call = call.name
    doc.claimed_at = now_datetime()
    doc.save(ignore_permissions=True)
    if issue:
        call.contact = doc.contact
        call.conversation = issue
    return doc.name


def manual_issue_match(invitation, call, number):
    """Disambiguation requires the exact signed callback and sent workline.

    This does not merge contacts, authorize historical access, or make
    ambiguous unsolicited/flow calls routable. A current owner, record,
    provider destination and stored outgoing invitation must all agree.
    """
    import frappe
    from onechat.inbox import issue_store as store
    from onechat.calling.direct_agent import registered
    from onechat.calling.issue_destination import contact_number

    agent = getattr(invitation, "target_agent", None)
    if (not agent or getattr(invitation, "requested_by", None) != agent
        or getattr(invitation, "origin_flow", None) or getattr(invitation, "target_flow", None)):
        return False
    if contact_number(call.account, invitation.contact) != number:
        return False
    issue = frappe.db.get_value(store.ISSUE, invitation.issue_conversation, store.FIELDS, as_dict=True)
    if (not issue or issue.issue_access_state != "Verified" or issue.status == "Resolved"
        or issue.channel != "WhatsApp" or issue.assigned_to != agent
        or (issue.contact, issue.whatsapp_account) != (invitation.contact, call.account)
        or not registered(agent, call.account) or not store.allowed(issue, agent)):
        return False
    return bool(frappe.db.exists(store.MESSAGE, {"name": invitation.message,
        "issue_conversation": issue.name, "whatsapp_contact": invitation.contact,
        "whatsapp_account": call.account, "issue_route_state": "Linked",
        "reference_doctype": store.ISSUE, "reference_name": issue.name,
        "type": "Outgoing", "content_type": "interactive", "to": number}))


def expire():
    import frappe
    from frappe.utils import now_datetime, get_datetime
    from onechat.calling.ledger import enabled
    if not enabled() or not frappe.db.table_exists(DOCTYPE):
        return
    now = now_datetime()
    rows = frappe.get_all(DOCTYPE, filters={"status":["in",["Invited","Preparing"]],"expires_at":["<=",now]},
        pluck="name",limit_page_length=100,order_by="expires_at asc")
    for name in rows:
        doc = frappe.get_doc(DOCTYPE,name,for_update=True)
        if doc.status in ("Invited","Preparing") and get_datetime(doc.expires_at) <= now:
            mark(doc,"Expired")
        frappe.db.commit()


def history_context(call):
    """Called only after the call history endpoint has checked visibility."""
    import frappe
    name = getattr(call, "call_invitation", None)
    if not name:
        return None
    row = frappe.db.get_value(DOCTYPE,name,["account","contact","voice_call","origin_flow","origin_version","status","target_agent","target_team"],as_dict=True)
    if not row or row.account != call.account or row.contact != call.contact or row.voice_call != call.name or row.status != "Claimed":
        return None
    # Never return session ID, payload digest, message body or raw customer input.
    result={"flow":row.origin_flow,"revision":row.origin_version or None}
    if getattr(row,"target_agent",None) or getattr(row,"target_team",None):result["direct"]=True
    return result
