"""Pure routing and migration decisions for independently owned customer issues.

The caller must supply rows from the authenticated customer/account scope.
Do not infer ownership from a customer identity or provider billing ID.
No Frappe dependency, writes or external effects.
"""
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Issue:
    key: str
    contact: str
    account: str
    opened: datetime
    closed: datetime | None = None
    status: str = "Open"


@dataclass(frozen=True)
class Decision:
    action: str
    issue: str | None = None
    previous: str | None = None
    reason: str = ""


def decide(contact, account, issues, *, reply=None, explicit=None, new=False, choose_existing=False):
    """Resolve only exact verified signals. Never guess when multiple issues exist.

    reply and explicit are trusted *issue keys*, resolved by a scoped provider
    message or a one-shot customer selection token, not raw input.
    """
    if not contact or not account:
        return Decision("hold", reason="missing_scope")
    scoped = {i.key:i for i in issues if i.contact == contact and i.account == account}
    if new and (reply is not None or explicit is not None):
        return Decision("hold", reason="conflicting_context")
    if reply is not None and explicit is not None and reply != explicit:
        return Decision("hold", reason="conflicting_context")
    if new:
        return Decision("create", reason="customer_requested")
    key = reply if reply is not None else explicit
    if key is not None:
        issue = scoped.get(key)
        if not issue:
            return Decision("hold", reason="unverified_context")
        if issue.status == "Resolved":
            return Decision("create", previous=issue.key, reason="resolved_followup")
        if issue.status in ("Open", "Pending"):
            return Decision("route", issue=issue.key, reason="explicit_context")
        return Decision("hold", reason="invalid_issue_state")
    active = [i for i in scoped.values() if i.status in ("Open","Pending")]
    if len(active) == 1:
        if choose_existing:
            return Decision("select", reason="customer_requested_choice")
        return Decision("route", issue=active[0].key, reason="single_active_issue")
    if not active:
        return Decision("create", reason="no_active_issue")
    return Decision("select", reason="multiple_active_issues")


def historical_issue(contact, account, created, issues):
    """One exact historical interval or manual review. End time is inclusive
    for legacy data; any overlap is ambiguous, including same-time boundaries.
    Never use today's contact owner to grant old message access.
    """
    if not contact or not account or not isinstance(created, datetime):
        return Decision("hold", reason="missing_scope")
    candidates = []
    for i in issues:
        if i.contact != contact or i.account != account:
            continue
        if not isinstance(i.opened, datetime) or i.status == "Resolved" and not i.closed:
            continue
        if i.opened <= created and (i.closed is None or created <= i.closed):
            candidates.append(i.key)
    if len(candidates) == 1:
        return Decision("route", issue=candidates[0], reason="unique_interval")
    return Decision("hold", reason="overlap" if candidates else "no_interval")


def readable(*, registered, account_allowed, assigned, user, supervisor, review=False):
    """Supervisors can review migrated history; agents require exact ownership."""
    return bool(user and registered and account_allowed and (supervisor or (not review and assigned == user)))


def alertable(*, registered, account_allowed, assigned, user, review=False):
    return readable(registered=registered, account_allowed=account_allowed,
                    assigned=assigned,user=user,supervisor=False,review=review)
