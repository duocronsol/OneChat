"""Read-only rating investigation: exact verified issue or truly legacy scope."""
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime, cint

from onechat.inbox import issue_security, issue_store as store
from onechat.workspace import session

STATUS = ("Rated", "Sent", "Queued", "Sending", "Skipped", "Uncertain", "Not requested")
STATUS_SQL = """case when c.csat_score between 1 and 3 then 'Rated'
    when c.csat_asked_at is not null then 'Sent'
    when ifnull(c.csat_delivery_state,'')!='' then c.csat_delivery_state
    else 'Not requested' end"""


def guard():
    session.require_admin()
    session.require_read(store.ISSUE)
    session.require_read(store.MESSAGE)
    session.require_read(store.CONTACT)
    if not issue_security.ready() or not store.enabled_agent(frappe.session.user):
        store.deny()


def scope(user):
    # Verified history is the issue workspace's own read scope. Historical
    # legacy ratings are visible only for exact-account, unmanaged contacts.
    current = issue_security.issue_predicate("c", user)
    from onechat.workspace import numbers
    from onechat.inbox import accounts
    hidden = sorted(set(numbers.hidden(user)) | accounts.blocked(user))
    account = "ifnull(c.whatsapp_account,'')!=''"
    if hidden:
        account += " and c.whatsapp_account not in (" + ",".join(frappe.db.escape(x) for x in hidden) + ")"
    legacy = """c.issue_access_state='Legacy' and """ + account + """ and not exists
        (select 1 from `tabOneChat Conversation` v where v.contact=c.contact and v.issue_access_state in ('Verified','Review'))
        and not exists (select 1 from `tabOneChat Message` m where m.whatsapp_contact=c.contact
            and m.issue_route_state in ('Linked','Review','Control'))"""
    return "(" + current + ") or (" + legacy + ")"


@frappe.whitelist(methods=["POST"])
def report(start=None, end=None, customer="", agent="", score="", status="", offset=0, limit=30):
    guard()
    try:
        until = get_datetime(end) if end else now_datetime()
        since = get_datetime(start) if start else until - timedelta(days=30)
    except (ValueError, TypeError):
        frappe.throw(_("Choose a valid date range."))
    if until < since or until - since > timedelta(days=366):
        frappe.throw(_("Choose a date range up to 366 days."))
    if not all(isinstance(x, str) and len(x) <= 140 for x in (customer, agent, str(score), status)):
        store.deny()
    if str(score) not in ("", "1", "2", "3") or status not in ("", *STATUS):
        store.deny()
    limit = max(1, min(cint(limit) or 30, 100))
    offset = max(0, min(cint(offset), 50000))
    params = {"since": since, "until": until, "limit": limit, "offset": offset}
    base = "c.status='Resolved' and c.resolved_at between %(since)s and %(until)s and (" + scope(frappe.session.user) + ")"
    joins = """ from `tabOneChat Conversation` c
        join `tabOneChat Contact` customer on customer.name=c.contact
        left join `tabUser` agent on agent.name=c.assigned_to
        left join `tabUser` resolver on resolver.name=c.resolved_by """
    clauses = [base]
    if customer.strip():
        params["search"] = "%" + customer.strip() + "%"
        clauses.append("(customer.contact_name like %(search)s or customer.mobile_no like %(search)s or c.contact like %(search)s or c.name like %(search)s or c.subject like %(search)s)")
    if agent:
        params["agent"] = agent
        clauses.append("c.assigned_to=%(agent)s")
    if str(score):
        params["score"] = int(score)
        clauses.append("c.csat_score=%(score)s")
    if status:
        params["status"] = status
        clauses.append("(" + STATUS_SQL + ")=%(status)s")
    where = " where " + " and ".join(clauses)
    totals = frappe.db.sql("""select count(*) as total,
        coalesce(sum(case when c.csat_score between 1 and 3 then 1 else 0 end),0) as rated,
        coalesce(sum(case when c.csat_score=3 then 1 else 0 end),0) as great,
        coalesce(sum(case when c.csat_score=2 then 1 else 0 end),0) as okay,
        coalesce(sum(case when c.csat_score=1 then 1 else 0 end),0) as poor,
        coalesce(sum(case when c.csat_asked_at is not null or c.csat_score between 1 and 3 then 1 else 0 end),0) as sent
        """ + joins + where, params, as_dict=True)[0]
    rows = frappe.db.sql("""select c.name,c.contact,customer.contact_name,customer.mobile_no,c.subject,
        c.whatsapp_account,c.assigned_to,agent.full_name as agent_name,c.resolved_by,resolver.full_name as resolver_name,
        c.resolution_reason,c.resolution_note,c.resolved_at,c.csat_score,c.csat_asked_at,c.csat_at,
        c.csat_delivery_reason,c.csat_queued_at,c.issue_access_state,
        """ + STATUS_SQL + """ as survey_status, prompt.status as provider_status
        """ + joins + """left join `tabOneChat Message` prompt on prompt.name=c.csat_message
            and prompt.issue_conversation=c.name and prompt.whatsapp_contact=c.contact
            and prompt.whatsapp_account=c.whatsapp_account and prompt.issue_route_state='Linked'
        """ + where + " order by c.resolved_at desc,c.name desc limit %(limit)s offset %(offset)s", params, as_dict=True)
    agents = frappe.db.sql("""select c.assigned_to as value, max(coalesce(agent.full_name,c.assigned_to)) as label
        """ + joins + " where " + base + " and ifnull(c.assigned_to,'')!='' group by c.assigned_to order by label limit 500",
        params, as_dict=True)
    return {"rows": rows, "totals": totals, "agents": agents, "offset": offset, "limit": limit}
