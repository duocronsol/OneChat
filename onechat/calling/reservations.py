"""Durable, short-lived answer leases. Never expose another agent or a token digest."""
import hashlib
import hmac
import secrets

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, now_datetime

WAITING = ("Ringing", "Queued")
LEASE_SECONDS = 45


def required(account):
	from onechat.calling.settings import feature
	return feature(account,"voice_reservation")


def deadline(doc):
	return getattr(doc, "answer_deadline", None)


def is_waiting(doc, now):
	return bool(doc and doc.status in WAITING and doc.prepared and not doc.agent
		and (not deadline(doc) or get_datetime(deadline(doc)) > now))


def active_owner(doc, now):
	owner = getattr(doc, "reservation_owner", None)
	until = getattr(doc, "reservation_until", None)
	if is_waiting(doc, now) and owner and until and get_datetime(until) > now:
		return owner
	return None


def digest(token):
	return hashlib.sha256(token.encode()).hexdigest()


def matches(doc, user, token, now):
	return bool(isinstance(token, str) and 20 <= len(token) <= 100
		and active_owner(doc, now) == user and hmac.compare_digest(
			str(getattr(doc, "reservation_digest", "") or ""), digest(token)))


def clear(doc):
	doc.reservation_owner = None
	doc.reservation_until = None
	doc.reservation_digest = None


def set_deadline(doc, seconds, now=None, source=None):
	clear(doc)
	doc.answer_deadline = add_to_date(now or now_datetime(), seconds=max(0, int(seconds)))
	doc.queue_source = source


def clear_waiting(doc):
	clear(doc)
	doc.answer_deadline = None
	doc.queue_source = None


def lock_user(user):
	rows = frappe.db.sql("select name from `tabUser` where name=%s for update", (user,))
	if not rows:
		frappe.throw(_("Agent is unavailable."), frappe.PermissionError)


def capacity_conflict(user, name, now, locking=False, *, mobile_parent=None):
	"""Advisory read for lists; use locking reads after User lock for mutations."""
	suffix = " for update" if locking else ""
	active = frappe.db.sql("select name from `tabOneChat Voice Call` where agent=%s and status in ('Connected','Held')" + suffix, (user,))
	if active:
		return "active"
	leased = frappe.db.sql("""select name from `tabOneChat Voice Call`
		where reservation_owner=%s and reservation_until>%s and status in ('Ringing','Queued')
		and (answer_deadline is null or answer_deadline>%s) and name!=%s""" + suffix, (user, now, now, name))
	if leased:
		return "leased"
	if frappe.db.table_exists("OneChat Outbound Attempt"):
		from onechat.calling.outbound_attempts import LIVE_SQL
		if frappe.db.sql("select name from `tabOneChat Outbound Attempt` where agent=%s and status in "+LIVE_SQL+suffix,(user,)):
			return "active"
	if frappe.db.table_exists("OneChat Call Session"):
		# Same User row lock serializes both transports on claim.
		for field in ("caller","callee"):
			if frappe.db.sql(f"select name from `tabOneChat Call Session` where {field}=%s and status in ('Ringing','Connecting','Connected')" + suffix,(user,)):
				return "active"
	from onechat.calling.mobile_admission import busy
	if busy(user,parent=mobile_parent,locking=locking):
		return "active"
	from onechat.calling.attended import busy as attended_busy
	if attended_busy(user,locking=locking):return "active"
	from onechat.calling.outbound_attended import busy as outbound_attended_busy
	if outbound_attended_busy(user,locking=locking):return "active"
	from onechat.calling.conference import busy as conference_busy
	if conference_busy(user,locking=locking):return "active"
	from onechat.calling.internal_transfer import busy as internal_transfer_busy
	if internal_transfer_busy(user,locking=locking):return "active"
	from onechat.calling.conference_conversion import busy as conversion_busy
	if conversion_busy(user,locking=locking):return "active"
	return None


def ensure_capacity(user, name):
	"""Serialize competing claims by the same user; current indexed locking reads."""
	lock_user(user)
	conflict = capacity_conflict(user, name, now_datetime(), locking=True)
	if conflict == "active":
		frappe.throw(_("Finish your current call first."))
	if conflict == "leased":
		frappe.throw(_("Finish your other call connection first."))


def eligible_for_transfer(doc, user):
	from onechat.calling.direct_agent import target_matches
	from onechat.calling.queue_redirect import audit, current_history
	history = audit(doc) if getattr(doc,"queue_redirect_log",None) else []
	if history is None or any(row.get("from")==user for row in current_history(doc,history)):
		return False
	return target_matches(doc, user) and not (getattr(doc, "queue_source", None) == "Transfer"
		and getattr(doc, "last_transfer_agent", None) == user)


def available_agent(user):
	from onechat.workspace.session import can_use_app
	return bool(can_use_app(user) and frappe.db.exists("OneChat User",
		{"user": user, "enabled": 1, "availability": "Available"}))


def issue(doc, user, now, *, token=None):
	"""Only called with user and call locked, after eligibility validation."""
	token = token or secrets.token_urlsafe(32)
	until = add_to_date(now, seconds=LEASE_SECONDS)
	if deadline(doc):
		until = min(get_datetime(deadline(doc)), until)
	doc.reservation_owner = user
	doc.reservation_until = until
	doc.reservation_digest = digest(token)
	return {"required": True, "token": token, "seconds": max(0, int((until-now).total_seconds()))}


def public_state(doc, user, now):
	if doc.status not in WAITING:
		return "inactive"
	if not doc.prepared:
		return "preparing"
	if not is_waiting(doc, now):
		return "expired"
	owner = active_owner(doc, now)
	return "yours" if owner == user else "reserved" if owner else "waiting"


@frappe.whitelist(methods=["POST"])
def reserve(name: str, held_name: str = None, device_token: str = None, held_transport: str = "inbound"):
	from onechat.calling.agent import guard, require_visible
	from onechat.calling.ledger import account_enabled, lock
	from onechat.calling.offers import may_answer
	guard()
	user = frappe.session.user
	from onechat.calling import inbound_switch, mixed_switch
	if held_transport not in ("inbound","outbound","internal") or (held_transport!="inbound" and not held_name):inbound_switch.deny()
	switch=mixed_switch if held_transport=="outbound" else inbound_switch
	if held_transport=="internal":
		from onechat.calling import internal_pair
		switch=internal_pair
	original = switch.second(user,name,held_name,device_token) if held_name else None
	if not original:
		ensure_capacity(user, name)
	doc = lock(name)
	require_visible(doc)
	from onechat.calling.mobile_admission import require_legacy_parent
	require_legacy_parent(name)
	if original:switch.candidate(original,doc,user)
	now = now_datetime()
	if not account_enabled(doc.account) or not is_waiting(doc, now):
		frappe.throw(_("Call is no longer available."))
	if not eligible_for_transfer(doc, user):
		frappe.throw(_("This call was transferred away from you."))
	if active_owner(doc, now):
		# Do not issue a second token even for the same user in another tab.
		frappe.throw(_("This call is already being connected."))
	if not may_answer(doc, user, now):
		frappe.throw(_("This call is currently offered to another agent."))
	if not original and not required(doc.account):
		return {"required": False}
	if not available_agent(user):
		frappe.throw(_("Set your availability to Available before answering."))
	result = issue(doc, user, now)
	doc.save(ignore_permissions=True)
	return result


@frappe.whitelist(methods=["POST"])
def cancel(name: str, token: str):
	from onechat.calling.agent import guard
	from onechat.calling.ledger import lock
	guard()
	doc = lock(name)
	# Never reveal call existence, ownership or status in a cancellation response.
	if doc and matches(doc, frappe.session.user, token, now_datetime()):
		clear(doc)
		doc.save(ignore_permissions=True)
		from onechat.calling.notify import incoming
		incoming(doc)
	return {"ok": True}


def expire():
	from onechat.calling.ledger import enabled, lock, CALL
	if not frappe.db.table_exists(CALL):
		return
	now = now_datetime()
	names = frappe.get_all(CALL, filters={"reservation_until": ["<=", now]},
		pluck="name", order_by="reservation_until asc", limit_page_length=100)
	for name in names:
		doc = lock(name)
		if doc and doc.reservation_until and get_datetime(doc.reservation_until) <= now:
			clear(doc)
			doc.save(ignore_permissions=True)
			if is_waiting(doc, now):
				from onechat.calling.notify import incoming
				incoming(doc)
		# Release each row lock before processing another call.
		frappe.db.commit()

	from onechat.calling.internal_sessions import expire_pending
	expire_pending()
	from onechat.calling.outbound_attempts import sweep
	sweep()
