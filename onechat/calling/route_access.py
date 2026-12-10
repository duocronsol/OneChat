"""Live inbound voice authorization, distinct from chat/history authorization.

Only a registered agent in the business account's scope may receive an
explicit route. A call grant never changes the contact, message, attachment
or history permission hooks. The caller of destination_allowed must be a
trusted route/transfer coordinator, not an arbitrary client endpoint.
"""
import frappe
from onechat.inbox import accounts, visibility
from onechat.workspace import session

WAITING = ("Ringing", "Queued")
ACTIVE = ("Connected", "Held")


def chat_access(doc, user):
    return bool(doc and getattr(doc,"contact",None) and session.can_use_app(user)
        and accounts.can_use(doc.account, user)
        and visibility.can_see(doc.contact, user)
        and session.can_read("OneChat Contact", doc.contact, user))


def destination_allowed(doc, user):
    from onechat.calling.direct_agent import registered
    if not doc or not doc.contact or not doc.account or not registered(user, doc.account):
        return False
    if not session.can_read("OneChat Contact", user=user):
        return False
    # Bind a route to the original business account and an enabled WhatsApp
    # contact. Do not grant authority for another account's conversation.
    row = frappe.db.get_value("OneChat Contact", doc.contact,
        ["disable", "channel", "whatsapp_account"], as_dict=True)
    return bool(row and not row.disable and row.channel == "WhatsApp"
        and row.whatsapp_account == doc.account)


def visible(doc, user):
    from onechat.calling.direct_agent import target_matches
    if not doc or not doc.contact or not target_matches(doc, user):
        return False
    team = getattr(doc,"queue_team",None)
    status = getattr(doc,"status",None)
    team_ok = not team or team in visibility.teams_of(user)
    if status in ACTIVE and getattr(doc,"agent",None) == user:
        # A previously accepted live leg can be controlled by its owner
        # after conversation reassignment; device and capacity checks remain
        # mandatory at the actual control endpoint.
        return destination_allowed(doc, user)
    if not team_ok:
        return False
    if chat_access(doc, user):
        return True
    if status not in WAITING:
        return False
    # Explicit routes only; ordinary direct staging calls to an unassigned
    # contact must not become visible to every agent.
    if status != "Queued" or not (getattr(doc,"queue_user",None) == user or (team and not getattr(doc,"queue_user",None))):
        return False
    from onechat.calling.reservations import deadline
    from frappe.utils import get_datetime, now_datetime
    end=deadline(doc)
    if not end or get_datetime(end)<=now_datetime():
        return False
    if team:
        from onechat.calling.ivr import team_allowed
        if not team_allowed(doc.account, team):
            return False
    return destination_allowed(doc, user)


def history_access(doc, user):
    """Historical and conversation projections always need chat access."""
    from onechat.calling.direct_agent import target_matches
    return bool(doc and target_matches(doc,user) and chat_access(doc,user)
        and (not getattr(doc,"queue_team",None) or doc.queue_team in visibility.teams_of(user)))
