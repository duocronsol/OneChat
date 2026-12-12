"""Initial native inbound admission: exclusive queued OneChat calls.

No OS ringing, media or provider side effects. The normal answer endpoint
consumes the same durable reservation seen by the browser.
"""

import hashlib
import time

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from onechat.calling import direct_agent, ledger, reservations
from onechat.calling import native_offer_policy as policy
from onechat.workspace.session import require_app_user

LIMIT = 8


def context(device_id):
	require_app_user()
	sid = frappe.session.sid
	request = frappe.request
	secret = frappe.conf.get("encryption_key")
	if (
		frappe.conf.get("onechat_native_offer_pilot") is not True
		or not policy.valid_id(device_id)
		or not sid
		or sid == "Guest"
		or not request
		or request.cookies.get("sid") != sid
		or not isinstance(secret, str)
		or len(secret) < 32
	):
		deny()
	return secret.encode(), (frappe.local.site, frappe.session.user, sid, device_id)


def deny():
	frappe.throw(_("Native call offer is unavailable."), frappe.PermissionError)


def eligible(doc, user, now):
	from onechat.calling import agent, inbound_switch, mobile_admission, offers

	return bool(
		doc
		and doc.status == "Queued"
		and doc.queue_user == user
		and doc.provider_accepted
		and doc.queue_since
		and reservations.deadline(doc)
		and inbound_switch.ready()
		and ledger.account_enabled(doc.account)
		and direct_agent.registered(user, doc.account)
		and reservations.available_agent(user)
		and not reservations.active_owner(doc, now)
		and agent.visible(doc, user)
		and not mobile_admission.owns_parent(doc.name)
		and offers.may_answer(doc, user, now)
	)


def scoped_offer(base, doc):
	"""The same queue clock can survive redirects; bind to the audit as well."""
	audit = doc.get("queue_redirect_log") or ""
	return [
		*base,
		doc.name,
		doc.account,
		doc.queue_user,
		doc.get("queue_team"),
		str(doc.queue_since),
		str(reservations.deadline(doc)),
		doc.get("queue_source"),
		hashlib.sha256(audit.encode()).hexdigest(),
	]


@frappe.whitelist(methods=["POST"])
def discover(device_id: str):
	key, base = context(device_id)
	user = frappe.session.user
	now = now_datetime()
	if reservations.capacity_conflict(user, "", now):
		return {"offers": []}
	names = frappe.get_all(
		ledger.CALL,
		filters={"status": "Queued", "queue_user": user, "answer_deadline": [">", now], "prepared": 1},
		pluck="name",
		order_by="queue_since asc, name asc",
		limit_page_length=LIMIT,
	)
	rows = []
	for name in names:
		doc = frappe.get_doc(ledger.CALL, name)
		now = now_datetime()
		if eligible(doc, user, now):
			remaining = min(
				policy.SECONDS, int((get_datetime(reservations.deadline(doc)) - now).total_seconds())
			)
			if remaining > 0:
				rows.append(
					{
						"id": name,
						"proof": policy.issue(key, scoped_offer(base, doc), int(time.time()), remaining),
					}
				)
	return {"offers": rows}


@frappe.whitelist(methods=["POST"])
def claim(device_id: str, offer_id: str, proof: str):
	key, base = context(device_id)
	if not policy.valid_id(offer_id):
		deny()
	user = frappe.session.user
	# Match the browser answer/redirect transaction order: lock the owning
	# user and validate capacity before locking the call row itself.
	reservations.ensure_capacity(user, offer_id)
	doc = ledger.lock(offer_id)
	now = now_datetime()
	if not eligible(doc, user, now) or not policy.verify(
		key, scoped_offer(base, doc), int(time.time()), proof
	):
		deny()
	from onechat.calling.mobile_admission import require_legacy_parent

	# Recheck under the same locking fence as an ordinary browser claim.
	require_legacy_parent(offer_id)
	result = reservations.issue(doc, user, now, token=policy.issue_lease(device_id))
	doc.save(ignore_permissions=True)
	return result
