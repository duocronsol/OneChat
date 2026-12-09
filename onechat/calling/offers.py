"""Optional timed agent offers. Does not change chat assignments or permissions."""
import frappe
from frappe.utils import get_datetime, now_datetime
from onechat.calling.state import Candidate, queue_order
from onechat.inbox import visibility
from onechat.calling.reservations import active_owner, required, available_agent, is_waiting, eligible_for_transfer

SLOT = 15


def rotating(account):
	from onechat.calling.settings import feature
	return feature(account,"voice_rotation")


def pick(candidates, preferred, elapsed, slot=SLOT):
	order = queue_order(candidates, preferred=preferred)
	return order[(max(0, int(elapsed)) // slot) % len(order)] if order else None


def offered(doc, now=None):
	from onechat.calling.agent import visible
	from onechat.calling.ledger import CALL
	from onechat.workspace.session import can_use_app

	now = get_datetime(now or now_datetime())
	owner = active_owner(doc, now)
	if owner:
		return owner
	if not rotating(doc.account):
		return None
	filters = {"enabled": 1, "availability": "Available"}
	rows = frappe.get_all("OneChat User", filters=filters, fields=["user", "last_voice_assigned_at"], limit_page_length=200)
	if doc.queue_team:
		members = set(frappe.get_all("OneChat Team Member", filters={"parenttype": "OneChat Team", "parent": doc.queue_team}, pluck="user"))
		rows = [row for row in rows if row.user in members]
	users = [row.user for row in rows]
	if not users:
		return None
	busy = set(frappe.get_all(CALL, filters={"agent": ["in", users], "status": ["in", ["Connected", "Held"]]}, pluck="agent"))
	leases = frappe.get_all(CALL, filters={"reservation_owner": ["in", users],
		"reservation_until": [">", now], "status": ["in", ["Ringing", "Queued"]], "name": ["!=", doc.name]},
		fields=["name", "status", "prepared", "agent", "reservation_owner", "reservation_until", "answer_deadline"],
		limit_page_length=200)
	busy.update(owner for row in leases if (owner := active_owner(row, now)))
	assigned = frappe.db.get_value("OneChat Contact", doc.contact, "assigned_to")
	candidates = [Candidate(row.user, True, int(row.user in busy), 1,
		int(get_datetime(row.last_voice_assigned_at).timestamp()) if row.last_voice_assigned_at else 0)
		for row in rows if can_use_app(row.user) and eligible_for_transfer(doc, row.user) and visible(doc, row.user)]
	start = doc.queue_since or doc.started_at
	elapsed = (now - get_datetime(start)).total_seconds() if start else 0
	return pick(candidates, assigned, elapsed)


def may_answer(doc, user, now=None):
	now = get_datetime(now or now_datetime())
	if not is_waiting(doc, now) or not eligible_for_transfer(doc, user):
		return False
	if frappe.conf.get("onechat_mobile_whatsapp_only_pilot") is True:
		from onechat.calling.mobile_route_policy import legacy_allowed
		if not legacy_allowed(doc):return False
	from onechat.calling.direct_agent import target, eligible
	if target(doc):
		if not eligible(doc, user):
			return False
		return not active_owner(doc, now) or active_owner(doc, now) == user
	owner = active_owner(doc, now)
	if owner:
		return owner == user
	if required(doc.account) and not available_agent(user):
		return False
	if not rotating(doc.account):
		return True
	return offered(doc, now) == user
