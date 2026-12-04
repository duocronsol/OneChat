"""Optional IVR assignment after verified media connection.

No assignment on queue entry, no reassignment, no team replacement, no
message/receipt mutations. Keep provider status and Inbox work off the heartbeat.
"""
import frappe
from frappe.utils import cint, get_datetime


def pending(doc):
    return bool(doc and getattr(doc, "assign_on_connect", 0) == 1
                and not getattr(doc, "assignment_outcome", None)
                and doc.status in ("Connected", "Held") and doc.agent
                and doc.contact and doc.last_handoff_at)


def schedule(doc):
    if not pending(doc):
        return
    name = doc.name
    def enqueue():
        try:
            frappe.enqueue("onechat.calling.flow_assignment.apply", name=name,
                queue="short", timeout=30, job_id="onechat-voice-assignment-"+name,
                deduplicate=True)
        except Exception:
            pass
    frappe.db.after_commit.add(enqueue)


def outcome(doc, row):
    from onechat.calling.direct_agent import registered
    from onechat.calling.agent import visible, account_enabled
    from onechat.inbox import visibility
    from onechat.workspace.session import can
    if not row or row.disable or row.channel != "WhatsApp" or row.whatsapp_account != doc.account:
        return "Ineligible"
    if row.conversation_status == "Resolved" and (not row.resolved_at
        or get_datetime(row.resolved_at) >= get_datetime(doc.started_at or doc.creation)):
        return "Resolved"
    if row.assigned_to:
        return "Already assigned"
    if (not account_enabled(doc.account) or not registered(doc.agent, doc.account)
        or not visible(doc,doc.agent) or not can("OneChat Contact","write",doc.contact,doc.agent)
        or (row.team and row.team not in visibility.teams_of(doc.agent))):
        return "Ineligible"
    return "Assigned"


def apply(name):
    from onechat.calling import ledger
    doc = frappe.get_doc(ledger.CALL,name)
    if not pending(doc):
        return
    # No call/contact lock is held while contacting the local media sidecar.
    epoch, agent = doc.last_handoff_at, doc.agent
    frappe.db.rollback()
    try:
        state = ledger.control(doc,"status")
    except Exception:
        return
    if state.get("agent") != "connected" or state.get("agent_ice") not in ("connected","completed"):
        return
    doc = ledger.lock(name)
    if not pending(doc) or doc.last_handoff_at != epoch or doc.agent != agent:
        return
    row = frappe.db.get_value("OneChat Contact",doc.contact,
        ["name","disable","channel","whatsapp_account","conversation_status","resolved_at","assigned_to","team"],
        as_dict=True,for_update=True)
    result = outcome(doc,row)
    if result == "Assigned":
        # Existing owner remains authoritative; conversation assignment does
        # not change call ownership. The contact lock serializes this write.
        frappe.db.set_value("OneChat Contact",row.name,"assigned_to",agent,update_modified=False)
        from onechat.workspace.audit import track
        track("OneChat Contact",row.name,[("assigned_to",None,agent)])
        # Keep this projection consistent with the open episode, if present.
        episode = frappe.db.get_value("OneChat Conversation",{"contact":row.name,"status":"Open"},
                    "name",order_by="opened_at desc",for_update=True)
        if episode:
            frappe.db.set_value("OneChat Conversation",episode,"assigned_to",agent,update_modified=False)
        # Publish ordinary Inbox refresh only. Do not trigger external assigned
        # webhooks or customer messages from this voice bookkeeping job.
        from onechat.inbox.conversations import publish
        publish(row.name)
    frappe.db.set_value(ledger.CALL,name,{"assignment_outcome":result,"assign_on_connect":0},update_modified=False)
    return result
