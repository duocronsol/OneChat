"""Audited conversation-to-ticket links. A link never grants ticket access."""
import hashlib
import frappe
from frappe import _

DOCTYPE = "OneChat Ticket Link"


def pin(contact, ticket):
	from onechat.inbox.conversation_actions import scoped_ticket
	from onechat.workspace.session import require
	require("OneChat Contact", "write", contact)
	doc = scoped_ticket(contact, ticket)
	key = hashlib.sha256((contact + "\n" + doc.name).encode()).hexdigest()
	if not frappe.db.exists(DOCTYPE, key):
		frappe.get_doc({"doctype": DOCTYPE, "link_key": key, "contact": contact,
			"ticket": doc.name, "linked_by": frappe.session.user}).insert(ignore_permissions=True, ignore_if_duplicate=True)
	return {"reference": doc.name, "status": doc.status}


def pinned(contact, tickets):
	if not tickets:
		return set()
	return set(frappe.get_all(DOCTYPE, filters={"contact": contact, "ticket": ["in", tickets]}, pluck="ticket"))
