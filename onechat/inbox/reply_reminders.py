"""Read-only scoped pending-reply snapshot for open OneChat clients.

Use persisted per-account incoming activity, not unread counters. Opening a
chat does not acknowledge a reply. Never send reminders to the customer.
"""
import frappe
from frappe.query_builder.functions import IfNull
from pypika.terms import ExistsCriterion

LIMIT = 100


@frappe.whitelist()
def pending():
    from onechat.inbox import accounts, conversations, service, visibility
    from onechat.workspace import numbers
    from onechat.workspace.session import can_read, is_admin, require_read
    conversations.guard()
    require_read("OneChat Message")
    c = frappe.qb.DocType("OneChat Contact")
    a = frappe.qb.DocType("OneChat Contact Account")
    m = frappe.qb.DocType("OneChat Message").as_("incoming")
    reply = frappe.qb.DocType("OneChat Message").as_("answer")
    hidden = set(numbers.hidden()) | set(accounts.blocked())
    teams = set(numbers.hidden_teams())
    condition = conversations.where(c, {"disable": 0, "conversation_status": "Open"})
    pool = IfNull(c.assigned_to, "") == ""
    if not is_admin():
        member_teams = visibility.teams_of(frappe.session.user)
        eligible_team = IfNull(c.team, "") == ""
        if member_teams:
            eligible_team |= c.team.isin(member_teams)
        pool &= eligible_team
    condition &= (pool | (c.assigned_to == frappe.session.user))
    if hidden:
        condition &= a.account.notin(sorted(hidden))
    if teams:
        condition &= (IfNull(c.team, "") == "") | c.team.notin(sorted(teams))
    incoming = (frappe.qb.from_(m).select(m.name).where(
        (m.whatsapp_contact == c.name) & (m.whatsapp_account == a.account)
        & (m.type == "Incoming") & (m.creation == a.last_incoming_at)
        & m.content_type.notin(service.NO_REPLY_NEEDED)))
    answered = (frappe.qb.from_(reply).select(reply.name).where(
        (reply.whatsapp_contact == c.name) & (reply.whatsapp_account == a.account)
        & (reply.type == "Outgoing") & (reply.creation >= a.last_incoming_at)
        & reply.source.isin(service.ANSWERS)
        & (IfNull(reply.status, "") != "failed")
        & (reply.content_type != "reaction")))
    rows = (frappe.qb.from_(a).join(c).on(
        (a.parent == c.name) & (a.parenttype == "OneChat Contact"))
        .select(c.name.as_("contact"), c.assigned_to, a.last_incoming_at)
        .where(condition & a.last_incoming_at.isnotnull()
               & ExistsCriterion(incoming) & ExistsCriterion(answered).negate())
        .orderby(a.last_incoming_at).limit(LIMIT + 1).run(as_dict=True))
    # Group multiple waiting accounts for the same contact, with no content
    # or phone number in the reminder result. The cap avoids alert storms.
    grouped = {}
    for row in rows[:LIMIT]:
        if not can_read("OneChat Contact", row.contact):
            continue
        grouped.setdefault(row.contact, {
            "contact": row.contact, "assigned": bool(row.assigned_to),
            "since": str(row.last_incoming_at),
        })
    return {"rows": list(grouped.values()), "limited": len(rows) > LIMIT}
