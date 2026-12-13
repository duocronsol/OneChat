"""Short-lived, durable native call push attempts on a single first-party site."""

import hashlib
import json
import os

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime

from onechat.calling import ledger, native_devices, native_offers, native_voip_tokens, reservations
from onechat.calling.native_offer_policy import valid_id

ATTEMPT = "OneChat Native Ring Attempt"
PROVIDERS = {
	"iOS": ("apns", native_voip_tokens.DIGEST_COLUMN, native_voip_tokens.delivery_target),
	"Android": ("fcm", native_voip_tokens.ANDROID_DIGEST_COLUMN, native_voip_tokens.delivery_target_android),
}
MAX_PER_PLATFORM = 8


def enabled():
	site = os.environ.get("ONECHAT_NATIVE_PUSH_SITE")
	return bool(
		site
		and site == frappe.local.site
		and frappe.conf.get("onechat_native_push_dispatch_pilot") is True
		and frappe.db.table_exists(ATTEMPT)
	)


def schedule(doc):
	"""Called by the normal incoming advisory; do not delay or alter call state."""
	if doc.status != "Queued" or not doc.get("prepared") or not valid_id(doc.name) or not enabled():
		return
	if not any(native_voip_tokens.pilot_origin(platform) for platform in PROVIDERS):
		return
	frappe.enqueue(
		"onechat.calling.native_push_outbox.fanout",
		offer=doc.name,
		epoch=epoch_for(doc),
		queue="short",
		timeout=20,
		enqueue_after_commit=True,
		at_front=True,
	)


def epoch_for(doc):
	return hashlib.sha256(
		json.dumps(native_offers.scoped_offer([], doc), separators=(",", ":")).encode()
	).hexdigest()


def _attempt_id(offer, epoch, platform, device):
	return hashlib.sha256(
		json.dumps([offer, epoch, platform, device], separators=(",", ":")).encode()
	).hexdigest()


def _current(offer, epoch):
	if not enabled() or not valid_id(offer) or not valid_id(epoch):
		return None
	try:
		doc = frappe.get_doc(ledger.CALL, offer)
	except frappe.DoesNotExistError:
		return None
	now = now_datetime()
	if (
		not doc.get("prepared")
		or doc.status != "Queued"
		or not doc.queue_user
		or not reservations.deadline(doc)
		or get_datetime(reservations.deadline(doc)) <= now
		or epoch_for(doc) != epoch
	):
		return None
	return doc


def fanout(offer, epoch):
	doc = _current(offer, epoch)
	if not doc:
		return
	valid_until = min(get_datetime(reservations.deadline(doc)), add_to_date(now_datetime(), seconds=30))
	for platform, (_provider, column, resolve) in PROVIDERS.items():
		if not native_voip_tokens.pilot_origin(platform):
			continue
		rows = frappe.get_all(
			native_devices.DOCTYPE,
			filters={
				"user": doc.queue_user,
				"platform": platform,
				"expires_at": [">", now_datetime()],
				column: ["is", "set"],
			},
			pluck="name",
			order_by="modified desc, name asc",
			limit_page_length=MAX_PER_PLATFORM,
		)
		for device in rows:
			if not resolve(offer, device, expected_epoch=epoch):
				continue
			key = _attempt_id(offer, epoch, platform, device)
			if frappe.db.exists(ATTEMPT, key):
				continue
			frappe.db.savepoint("onechat_native_ring")
			try:
				frappe.get_doc(
					{
						"doctype": ATTEMPT,
						"attempt_id": key,
						"offer": offer,
						"route_epoch": epoch,
						"platform": platform,
						"device_key": device,
						"state": "Pending",
						"valid_until": valid_until,
					}
				).insert(ignore_permissions=True)
			except frappe.DuplicateEntryError:
				frappe.db.rollback(save_point="onechat_native_ring")
				continue
			frappe.enqueue(
				"onechat.calling.native_push_outbox.dispatch",
				attempt=key,
				queue="short",
				timeout=15,
				enqueue_after_commit=True,
				at_front=True,
			)


def _finish(attempt, state):
	frappe.db.set_value(ATTEMPT, attempt, "state", state)
	frappe.db.commit()


def dispatch(attempt):
	from onechat.calling.native_call_push_transport import send

	if not enabled() or not valid_id(attempt):
		return
	row = frappe.db.get_value(
		ATTEMPT,
		attempt,
		["offer", "route_epoch", "platform", "device_key", "state", "valid_until"],
		as_dict=True,
		for_update=True,
	)
	if not row or row.state != "Pending":
		frappe.db.rollback()
		return
	if row.valid_until <= now_datetime():
		_finish(attempt, "Expired")
		return
	frappe.db.set_value(ATTEMPT, attempt, "state", "Sending")
	# Commit before any network operation. A crashed/ambiguous attempt is never replayed.
	frappe.db.commit()
	try:
		if row.platform not in PROVIDERS or not _current(row.offer, row.route_epoch):
			_finish(attempt, "Skipped")
			return
		provider, _, resolve = PROVIDERS[row.platform]
		if attempt != _attempt_id(row.offer, row.route_epoch, row.platform, row.device_key):
			_finish(attempt, "Skipped")
			return

		def fresh():
			# End the read snapshot so auth delays cannot hide rerouting or revocation.
			frappe.db.rollback()
			if row.valid_until <= now_datetime() or not enabled():
				return None
			return resolve(row.offer, row.device_key, expected_epoch=row.route_epoch)

		target = fresh()
		if not target:
			_finish(attempt, "Skipped")
			return
		result = send(provider, target, refresh=fresh)
		if result == "retire":
			native_voip_tokens.retire(row.platform, row.device_key, target)
		state = {
			"accepted": "Accepted",
			"retire": "Retired",
			"failed": "Failed",
			"skipped": "Skipped",
		}.get(result, "Unknown")
		_finish(attempt, state)
	except Exception:
		# The exception may include a provider URL or token. Record only the outcome.
		frappe.db.rollback()
		_finish(attempt, "Unknown")


def sweep():
	if not enabled():
		return
	now = now_datetime()
	frappe.db.set_value(ATTEMPT, {"valid_until": ["<", now], "state": "Pending"}, "state", "Expired")
	frappe.db.set_value(
		ATTEMPT, {"valid_until": ["<", add_to_date(now, minutes=-2)], "state": "Sending"}, "state", "Unknown"
	)
	frappe.db.delete(ATTEMPT, {"valid_until": ["<", add_to_date(now, days=-2)]})
