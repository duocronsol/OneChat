"""Issue-scoped assignment using the existing OneChat agent eligibility rules."""

import frappe
from frappe.query_builder.functions import Count
from frappe.utils import cint, now_datetime

ISSUE = "OneChat Conversation"
CONTACT = "OneChat Contact"
AGENT = "OneChat User"


def pick(contact, account):
    """Return (owner, team), respecting availability, team and issue load."""
    from onechat.inbox import accounts, routing, issue_store
    settings = routing.config()
    if not cint(settings.get("auto_assign")):
        return None, None

    contact_row = frappe.db.get_value(CONTACT, contact, ["team"], as_dict=True) or frappe._dict()
    configured_team = settings.get("assign_team") or contact_row.team
    account_teams = accounts.teams_for(account)
    pool = sorted(account_teams) if account_teams and configured_team not in account_teams else configured_team
    agents = [
        row for row in routing.eligible_agents(settings, pool)
        if issue_store.enabled_agent(row.user) and issue_store.account_allowed(account, row.user)
    ]
    if not agents:
        return None, None

    users = [row.user for row in agents]
    loads = routing.open_load(users)
    issue = frappe.qb.DocType(ISSUE)
    issue_load = (
        frappe.qb.from_(issue)
        .select(issue.assigned_to, Count("*"))
        .where(
            issue.assigned_to.isin(users)
            & (issue.issue_access_state == "Verified")
            & issue.status.isin(["Open", "Pending"])
        )
        .groupby(issue.assigned_to)
        .run()
    )
    loads.update({user: loads.get(user, 0) + cint(count) for user, count in issue_load})

    capacity = cint(settings.get("assign_capacity"))
    if capacity > 0:
        agents = [row for row in agents if loads.get(row.user, 0) < capacity]
        if not agents:
            return None, None

    if cint(settings.get("assign_sticky")):
        previous = frappe.get_all(
            ISSUE,
            filters={"contact": contact, "whatsapp_account": account, "assigned_to": ["in", users]},
            fields=["assigned_to"],
            order_by="opened_at desc,name desc",
            limit_page_length=1,
        )
        if previous:
            sticky = next((row for row in agents if row.user == previous[0].assigned_to), None)
            if sticky:
                selected = sticky
            else:
                selected = None
        else:
            selected = None
    else:
        selected = None

    if not selected:
        if settings.get("assign_method") == routing.LEAST_BUSY:
            selected = min(agents, key=lambda row: (loads.get(row.user, 0), *routing.turn(row)))
        else:
            selected = min(agents, key=routing.turn)

    team = configured_team
    if isinstance(pool, list):
        team = next((name for name in pool if selected.user in routing.team_members(name)), None)
    frappe.db.set_value(AGENT, selected.name, "last_assigned_at", now_datetime(), update_modified=False)
    return selected.user, team
