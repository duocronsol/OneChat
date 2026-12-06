"""Read-only typed call activity for the native contact conversation.

Keep this projection separate from messages, messaging windows and receipts.
Use the same authorization as agent call history plus Inbox visibility preferences.
"""
import json
import frappe
from onechat.calling.agent import guard, visible
from onechat.calling.ledger import CALL, FINAL
from onechat.calling.graph import NODE_TYPES
from onechat.inbox import visibility

LIMIT = 100
ACTIVE = ("Ringing", "IVR", "Queued", "Connected", "Held")
FIELDS = ["name", "contact", "account", "status", "agent", "queue_user",
          "queue_team", "creation", "started_at", "accepted_at",
          "ivr_first_prompt_at", "first_agent_at", "ended_at", "ivr_trace",
          "handoff_count", "transfer_count"]


def safe_steps(value):
    try:
        steps = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(steps, list):
        return []
    return [step for step in steps[:100] if isinstance(step, str) and step in NODE_TYPES]


def project(row):
    from onechat.calling.history import seconds
    from onechat.calling import reviews
    return {
        "kind": "call", "name": row.name, "creation": row.started_at or row.creation,
        "status": row.status, "channel": "WhatsApp", "direction": "Inbound",
        "unreviewed": reviews.is_unreviewed(row),
        "accepted_at": row.accepted_at, "first_prompt_at": row.ivr_first_prompt_at,
        "first_agent_at": row.first_agent_at, "ended_at": row.ended_at,
        "duration_seconds": seconds(row.accepted_at, row.ended_at),
        "steps": safe_steps(row.ivr_trace),
        "handoff_count": row.handoff_count or 0, "transfer_count": row.transfer_count or 0,
    }


@frappe.whitelist()
def timeline(contact: str):
    guard()
    if not isinstance(contact, str) or not contact or len(contact) > 140:
        frappe.throw("Invalid conversation.")
    visibility.check(contact)
    if not frappe.db.table_exists(CALL):
        return {"rows": [], "limited": False}
    from onechat.workspace import numbers
    hidden = set(numbers.hidden())
    hidden_teams = set(numbers.hidden_teams())
    # Prefer active calls so an old but live call cannot vanish from the thread.
    filters = {"contact": contact}
    if hidden:
        filters["account"] = ["not in", sorted(hidden)]
    from onechat.calling import reviews
    rows = []
    for states in (ACTIVE, sorted(FINAL)):
        if states != ACTIVE:
            rows.extend(project(row) for row in reviews.pending_rows(contact, FIELDS, LIMIT+1))
        batch = frappe.get_all(CALL, filters={**filters, "status": ["in", list(states)]},
            fields=FIELDS, order_by="creation desc, name desc", limit_page_length=LIMIT+1)
        rows.extend(project(row) for row in batch[:LIMIT]
                    if row.contact == contact and row.account not in hidden
                    and row.queue_team not in hidden_teams and visible(row))
    from onechat.calling import outbound_history
    outgoing=outbound_history.rows(contact,hidden,LIMIT) if frappe.db.table_exists("OneChat Outbound Attempt") else []
    # Prioritize active calls (both directions), then unreviewed missed
    # calls, then chronological history. Never let outbound history bury
    # active inbound IVR or waiting calls.
    rows.extend(outgoing)
    # No raw counts, hidden identities, provider payloads or assignment tokens.
    # Report a page limit only from visible projected records.
    unique = list({row['name']: row for row in rows}.values())
    def priority(row):
        active=row["status"] in ACTIVE or (row.get("direction")=="Outbound" and row["status"] in outbound_history.PUBLIC_ACTIVE)
        return (int(active),int(bool(row.get("unreviewed"))),str(row["creation"]),row["name"])
    selected = sorted(unique,key=priority,reverse=True)[:LIMIT]
    selected.sort(key=lambda row: (str(row["creation"]), row["name"]), reverse=True)
    return {"rows": selected, "limited": len(unique) >= LIMIT}
