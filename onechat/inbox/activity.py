"""Permission-scoped call activity projection for existing contacts.

Calls never modify message timestamps, unread counts or the WhatsApp reply window.
Filter and order before pagination. The call ledger remains authoritative.
"""
import frappe
from frappe.query_builder.functions import Coalesce, IfNull, Max, Sum
from pypika import Case, CustomFunction
from pypika.terms import ExistsCriterion, ValueWrapper
from onechat.calling import reviews
from onechat.inbox import accounts, visibility
from onechat.workspace import numbers

CALL = "OneChat Voice Call"
CONTACT = "OneChat Contact"
ACTIVE = ("Ringing", "IVR", "Queued", "Connected", "Held")
TYPES = ("all", "calls", "chats", "active", "missed")
Greatest = CustomFunction("GREATEST", ["left", "right"])


def scoped_calls():
    """Mirror agent.visible, plus the Inbox view preferences and native permissions."""
    call = frappe.qb.DocType(CALL)
    user = frappe.session.user
    teams = sorted(set(visibility.teams_of(user)) - set(numbers.hidden_teams()))
    hidden = sorted(set(numbers.hidden()) | set(accounts.blocked(user)))
    # Frappe's permission-aware SELECT also handles user permissions beyond
    # OneChat's team/owner criterion. It is embedded, not materialized.
    permitted = frappe.get_list(CONTACT, fields=["name"], filters={"disable": 0},
                                order_by="name asc", limit_page_length=0, run=False)
    condition = call.contact.isin(permitted)
    if hidden:
        condition &= call.account.notin(hidden)
    condition &= (IfNull(call.queue_team, "") == "") | call.queue_team.isin(teams or [""])
    condition &= ((call.status != "Queued") | (IfNull(call.queue_user, "") == "") |
                  (call.queue_user == user))
    return call, condition


def visible_calls():
    call, condition = scoped_calls()
    user = frappe.session.user
    stamp = Coalesce(call.ended_at, call.started_at, call.creation)
    query = frappe.qb.from_(call)
    missed = ValueWrapper(0)
    if reviews.ready():
        receipt = frappe.qb.DocType(reviews.DOCTYPE)
        query = query.left_join(receipt).on((receipt.call == call.name) & (receipt.user == user))
        missed = Sum(Case().when((call.status == "Missed") & (call.ended_at >= reviews.cutoff()) &
                                 receipt.name.isnull(), 1).else_(0))
    return (query.select(call.contact, Max(stamp).as_("last_call_at"),
                Sum(Case().when(call.status.isin(ACTIVE), 1).else_(0)).as_("active_call_count"),
                missed.as_("missed_call_count"))
        .where(condition).groupby(call.contact)).as_("call_activity")


def unread_condition(contact, hidden):
    return numbers.account_rows(contact, hidden, unread=True) if hidden else contact.unread_count > 0


def join_unread(query, contact, hidden=None):
    # Use identical pre-pagination conditions for unread counts and list.
    hidden = sorted(set(hidden or []) | set(accounts.blocked()))
    condition = unread_condition(contact, hidden)
    if frappe.db.table_exists(CALL):
        calls = visible_calls()
        query = query.left_join(calls).on(calls.contact == contact.name)
        condition |= calls.missed_call_count > 0
    return query.where(condition)


def apply(query, contact, activity="all", hidden=None, unread_only=False):
    """Return query and sortable expression; unknown filters fall back to all."""
    activity = activity if activity in TYPES else "all"
    hidden = sorted(set(hidden or []) | set(accounts.blocked()))
    chat = contact.last_message_at
    if hidden:
        row = frappe.qb.DocType("OneChat Contact Account")
        latest = (frappe.qb.from_(row).select(Max(row.last_message_at))
            .where((row.parent == contact.name) & (row.parenttype == CONTACT) & row.account.notin(hidden)))
        history = (frappe.qb.from_(row).select(row.name)
            .where((row.parent == contact.name) & (row.parenttype == CONTACT)))
        fallback = ~ExistsCriterion(history) & numbers.excluded(contact.whatsapp_account, hidden)
        chat = Coalesce(latest, Case().when(fallback, contact.last_message_at).else_(None))
    if not frappe.db.table_exists(CALL):
        if activity in ("calls", "active", "missed"):
            query = query.where(contact.name == "")
        elif activity == "chats":
            query = query.where(chat.isnotnull())
        if unread_only:
            query = query.where(unread_condition(contact, hidden))
        return query.select(chat.as_("last_activity_at"), chat.as_("last_visible_chat_at"), ValueWrapper(0).as_("missed_call_count")), chat
    calls = visible_calls()
    query = query.left_join(calls).on(calls.contact == contact.name)
    stamp = Coalesce(Greatest(chat, calls.last_call_at), chat, calls.last_call_at)
    query = query.select(calls.last_call_at, IfNull(calls.active_call_count, 0).as_("active_call_count"),
                         stamp.as_("last_activity_at"), chat.as_("last_visible_chat_at"),
                         IfNull(calls.missed_call_count, 0).as_("missed_call_count"))
    if unread_only:
        query = query.where(unread_condition(contact, hidden) | (calls.missed_call_count > 0))
    if activity == "calls":
        query = query.where(calls.last_call_at.isnotnull())
    elif activity == "active":
        query = query.where(calls.active_call_count > 0)
    elif activity == "chats":
        query = query.where(chat.isnotnull())
    elif activity == "missed":
        query = query.where(calls.missed_call_count > 0)
    return query, stamp
