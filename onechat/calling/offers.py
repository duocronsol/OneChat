"""Optional timed agent offers. Does not change chat assignments or permissions."""
import frappe
from frappe.utils import get_datetime, now_datetime
from onechat.calling.state import Candidate, queue_order
from onechat.inbox import visibility

SLOT = 15


def rotating(account):
	config = frappe.conf.get("onechat_voice_rotation_accounts") or []
	return isinstance(config, list) and account in config


def pick(candidates, preferred, elapsed, slot=SLOT):
	order = queue_order(candidates, preferred=preferred)
	return order[(max(0, int(elapsed)) // slot) % len(order)] if order else None


def offered(doc, now=None):
	from onechat.calling.agent import visible
	from onechat.calling.ledger import CALL
	from onechat.workspace.session import can_use_app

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
	assigned = frappe.db.get_value("OneChat Contact", doc.contact, "assigned_to")
	candidates = [Candidate(row.user, True, int(row.user in busy), 1,
		int(get_datetime(row.last_voice_assigned_at).timestamp()) if row.last_voice_assigned_at else 0)
		for row in rows if can_use_app(row.user) and visible(doc, row.user)]
	start = doc.queue_since or doc.started_at
	elapsed = (get_datetime(now or now_datetime()) - get_datetime(start)).total_seconds() if start else 0
	return pick(candidates, assigned, elapsed)


def may_answer(doc, user, now=None):
	if not rotating(doc.account):
		return True
	return offered(doc, now) == user
