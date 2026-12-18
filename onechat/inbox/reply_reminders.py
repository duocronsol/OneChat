"""Read-only scoped repeating alerts for unread, unanswered messages.

A read acknowledgement stops the recurring chime, not the reply/SLA clock.
Never send reminders to the customer or ring for another agent’s issue.
"""
import frappe
from frappe.query_builder.functions import IfNull
from pypika.terms import ExistsCriterion

LIMIT = 100


def pending_issues(user):
    from onechat.inbox import issue_security, issue_store as store
    if not issue_security.ready() or not store.enabled_agent(user):
        return []
    predicate = issue_security.issue_predicate("i", user)
    return frappe.db.sql(
        f"""select i.name as issue, max(m.creation) as since
        from `tabOneChat Conversation` i
        join `tabOneChat Message` m on m.issue_conversation=i.name
          and m.whatsapp_contact=i.contact and m.whatsapp_account=i.whatsapp_account
        where i.assigned_to=%s and i.status in ('Open','Pending') and {predicate}
          and coalesce(i.issue_unread_count,0)>0
          and (i.issue_snoozed_until is null or i.issue_snoozed_until<=now())
          and m.issue_route_state='Linked' and m.type='Incoming'
          and m.content_type not in ('flow','reaction')
          and not exists (select 1 from `tabOneChat Message` answer
             where answer.issue_conversation=i.name and answer.whatsapp_contact=i.contact
               and answer.whatsapp_account=i.whatsapp_account and answer.issue_route_state='Linked'
               and answer.type='Outgoing' and answer.source in ('Agent','Bot')
               and lower(ifnull(answer.status,'')) in ('success','sent','delivered','read')
               and answer.content_type!='reaction' and answer.creation>=m.creation)
        group by i.name order by since asc,i.name asc limit {LIMIT + 1}""",
        (user,), as_dict=True)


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
    condition &= (c.assigned_to == frappe.session.user) & (IfNull(a.unread_count, 0) > 0)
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
        if not visibility.assigned_recipient(row.contact,frappe.session.user):
            continue
        grouped.setdefault(row.contact, {
            "contact": row.contact, "assigned": bool(row.assigned_to),
            "since": str(row.last_incoming_at),
        })
    issue_rows = pending_issues(frappe.session.user)
    combined = [*grouped.values(), *[{"issue": r.issue, "since": str(r.since), "assigned": True} for r in issue_rows]]
    combined.sort(key=lambda r: r.get("since") or "")
    return {"rows": combined[:LIMIT], "limited": len(rows) > LIMIT or len(combined) > LIMIT}
