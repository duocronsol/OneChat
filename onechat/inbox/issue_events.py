"""Permission-scoped thread invalidation, independent of personal alerts."""
import frappe

from onechat.inbox import issue_store as store
from onechat.workspace import session

EVENT = "onechat_issue_message"


def publish(issue):
    """Refresh verified threads for the owner and read-authorized supervisors.

    This is a data refresh signal, not a notification. It carries no message
    content, never broadcasts to the site, and the thread RPC rechecks access.
    """
    try:
        row = frappe.db.get_value(store.ISSUE, issue, store.FIELDS, as_dict=True)
        if not row or row.issue_access_state != "Verified":
            return
        users = set(frappe.get_all("Has Role", filters={
            "parenttype": "User", "parentfield": "roles",
            "role": ["in", sorted(session.ADMIN_ROLES)],
        }, pluck="parent", limit_page_length=0))
        users.update(("Administrator", row.assigned_to))
        for user in sorted(u for u in users if u and u != "Guest"):
            if not store.allowed(row, user):
                continue
            if not (session.can_read(store.ISSUE, user=user) and session.can_read(store.MESSAGE, user=user)):
                continue
            # An explicit room prevents a background task ID from implicitly
            # redirecting the targeted event to a task-progress room.
            frappe.publish_realtime(EVENT, {"issue": row.name}, user=user, room=f"user:{user}", after_commit=True)
    except Exception:
        # Advisory invalidation must not roll back a committed message.
        # The active workspace also has bounded permission-checked recovery.
        frappe.logger("onechat").warning("Issue realtime invalidation failed")
