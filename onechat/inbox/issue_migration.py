"""Read-only legacy history inventory. No live cutover or assignment inference.

Migration uses a new issue link, not WhatsApp's provider billing conversation_id.
Historical assignment is untrusted until reviewed. All unresolved/ambiguous
records remain retained and unavailable in the future ordinary-agent issue API.
"""

from collections import Counter, defaultdict

import frappe
from frappe import _
from frappe.utils import get_datetime

from onechat.inbox.issue_policy import Issue, historical_issue


def audit():
	rows = frappe.get_all(
		"OneChat Conversation",
		fields=["name", "contact", "whatsapp_account", "opened_at", "resolved_at", "status", "assigned_to"],
		order_by="contact asc,opened_at asc,name asc",
		limit_page_length=0,
	)
	by_contact = defaultdict(list)
	for row in rows:
		if row.opened_at:
			by_contact[row.contact].append(
				Issue(
					row.name,
					row.contact,
					row.whatsapp_account,
					get_datetime(row.opened_at),
					get_datetime(row.resolved_at) if row.resolved_at else None,
					row.status,
				)
			)
	counts = Counter()
	contacts = frappe.get_all(
		"OneChat Message",
		fields=["name", "whatsapp_contact", "whatsapp_account", "creation"],
		order_by="creation asc,name asc",
		limit_page_length=0,
	)
	for row in contacts:
		result = historical_issue(
			row.whatsapp_contact,
			row.whatsapp_account,
			get_datetime(row.creation),
			by_contact[row.whatsapp_contact],
		)
		counts[result.reason] += 1
	return {
		"messages": len(contacts),
		"legacy_episodes": len(rows),
		"matches_requiring_ownership_review": counts["unique_interval"],
		"unmatched_or_ambiguous": len(contacts) - counts["unique_interval"],
		"reasons": dict(sorted(counts.items())),
	}


def stage_legacy():
	"""Maintenance-only staging of legacy rows; not a patch or public RPC.

	Caller must pause all OneChat inbound/outbound/automation writers and
	retain rollback. Never approve an owner's access on an inferred interval.
	Re-running leaves explicit verified/linked decisions unchanged.
	"""
	if frappe.session.user != "Administrator" or not frappe.conf.get("maintenance_mode"):
		frappe.throw(
			_("Legacy issue staging requires maintenance and Administrator."), frappe.PermissionError
		)
	return _stage()


def _stage():
	rows = frappe.get_all(
		"OneChat Conversation",
		filters={"issue_access_state": ["in", ["Legacy", "Review"]]},
		fields=["name", "contact", "whatsapp_account", "opened_at", "resolved_at", "status"],
		order_by="contact asc,opened_at asc,name asc",
		limit_page_length=0,
	)
	by_contact = defaultdict(list)
	for row in rows:
		frappe.db.set_value(
			"OneChat Conversation", row.name, "issue_access_state", "Review", update_modified=False
		)
		if row.opened_at:
			by_contact[row.contact].append(
				Issue(
					row.name,
					row.contact,
					row.whatsapp_account,
					get_datetime(row.opened_at),
					get_datetime(row.resolved_at) if row.resolved_at else None,
					row.status,
				)
			)
	counts = Counter()
	cursor = ""
	while True:
		messages = frappe.get_all(
			"OneChat Message",
			filters={"name": [">", cursor]},
			fields=[
				"name",
				"whatsapp_contact",
				"whatsapp_account",
				"creation",
				"issue_conversation",
				"issue_route_state",
			],
			order_by="name asc",
			limit_page_length=200,
		)
		if not messages:
			break
		for row in messages:
			cursor = row.name
			if row.issue_route_state in ("Linked", "Control") or row.issue_conversation:
				counts["preserved"] += 1
				continue
			result = historical_issue(
				row.whatsapp_contact,
				row.whatsapp_account,
				get_datetime(row.creation),
				by_contact[row.whatsapp_contact],
			)
			frappe.db.set_value(
				"OneChat Message",
				row.name,
				{"issue_conversation": result.issue, "issue_route_state": "Review"},
				update_modified=False,
			)
			counts[result.reason] += 1
	return dict(counts)
