"""Automatic push fan-out and durable per-device attempt state.

Never retry an ambiguous provider send. Pending attempts can be recovered by
the scheduler; the initial post-commit event enqueue is best effort.
"""

import hashlib
import json

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime
from frappe.utils.password import decrypt

DELIVERY = "OneChat Push Delivery"
DEVICE = "OneChat Push Device"
MAX_FANOUT = 100
STATES = {
	"accepted": "Accepted",
	"expired": "Expired",
	"failed": "Failed",
	"unknown": "Unknown",
	"not_ready": "Skipped",
}


def enabled():
	return (
		frappe.db.table_exists(DELIVERY)
		and frappe.db.table_exists(DEVICE)
		and frappe.db.has_column(DEVICE, "automatic_alerts")
	)


def enqueue(kind, source):
	try:
		if (
			kind == "internal_message"
			and "internal_message"
			not in (frappe.get_meta(DELIVERY).get_field("event_kind").options or "").splitlines()
		):
			return
		if not enabled() or not frappe.db.exists(
			DEVICE, {"automatic_alerts": 1, "expires_at": [">", now_datetime()]}
		):
			return
		frappe.enqueue(
			"onechat.workspace.push_outbox.fanout",
			kind=kind,
			source=source,
			queue="short",
			timeout=90,
			enqueue_after_commit=True,
			at_front=kind == "call",
		)
	except Exception:
		# Alerts are advisory and never abort a call or incoming message.
		return


def event_window(kind, source):
	if kind == "call":
		row = frappe.db.get_value(
			"OneChat Voice Call", source, ["creation", "queue_since", "answer_deadline"], as_dict=True
		)
		if not row:
			return None, None
		start = get_datetime(row.queue_since or row.creation)
		until = add_to_date(start, seconds=45)
		if row.answer_deadline:
			until = min(until, get_datetime(row.answer_deadline))
		return str(start), until
	if kind in ("message", "internal_message"):
		dt = "OneChat Thread Activity" if kind == "internal_message" else "OneChat Message"
		start = frappe.db.get_value(dt, source, "creation")
		return (str(start), add_to_date(start, seconds=300)) if start else (None, None)
	return None, None


def delivery_id(kind, source, epoch, device):
	return hashlib.sha256(
		json.dumps([kind, source, epoch, device], separators=(",", ":")).encode()
	).hexdigest()


def fanout(kind, source):
	from onechat.workspace.push_policy import eligible

	if not enabled():
		return
	epoch, until = event_window(kind, source)
	if not until or until <= now_datetime():
		return
	filters = {"automatic_alerts": 1, "expires_at": [">", now_datetime()]}
	if kind == "call" and frappe.db.has_column(DEVICE, "transport"):
		filters["transport"] = ["!=", "Expo"]
	rows = frappe.get_all(
		DEVICE, filters=filters, fields=["name", "user"], order_by="name asc", limit_page_length=MAX_FANOUT
	)
	eligibility = {}
	for row in rows:
		if row.user not in eligibility:
			try:
				eligibility[row.user] = eligible(kind, source, row.user)
			except Exception:
				eligibility[row.user] = False
		if not eligibility[row.user]:
			continue
		key = delivery_id(kind, source, epoch, row.name)
		if frappe.db.exists(DELIVERY, key):
			continue
		frappe.db.savepoint("onechat_push_attempt")
		try:
			frappe.get_doc(
				{
					"doctype": DELIVERY,
					"delivery_id": key,
					"user": row.user,
					"device": row.name,
					"source_name": source,
					"event_kind": kind,
					"state": "Pending",
					"expires_at": until,
				}
			).insert(ignore_permissions=True)
		except frappe.DuplicateEntryError:
			frappe.db.rollback(save_point="onechat_push_attempt")
			continue
		frappe.enqueue(
			"onechat.workspace.push_outbox.deliver",
			name=key,
			queue="short",
			timeout=30,
			enqueue_after_commit=True,
			at_front=kind == "call",
		)


def finish(name, state):
	frappe.db.set_value(DELIVERY, name, {"state": state, "finished_at": now_datetime()})
	frappe.db.commit()


def deliver(name):
	from onechat.workspace import push_delivery
	from onechat.workspace.push_policy import eligible
	from onechat.workspace.push_validation import validate

	row = frappe.db.get_value(
		DELIVERY,
		name,
		["name", "user", "device", "event_kind", "source_name", "state", "expires_at"],
		as_dict=True,
		for_update=True,
	)
	if not row or row.state != "Pending":
		frappe.db.rollback()
		return
	if row.expires_at <= now_datetime():
		finish(name, "Expired")
		return
	frappe.db.set_value(DELIVERY, name, "state", "Sending")
	frappe.db.commit()
	try:
		fields = ["user", "expires_at", "automatic_alerts", "encrypted_subscription"]
		if frappe.db.has_column(DEVICE, "transport"):
			fields.append("transport")
		device = frappe.db.get_value(DEVICE, row.device, fields, as_dict=True)
		if (
			not device
			or device.user != row.user
			or not device.automatic_alerts
			or device.expires_at <= now_datetime()
			or not eligible(row.event_kind, row.source_name, row.user)
		):
			finish(name, "Skipped")
			return
		epoch, until = event_window(row.event_kind, row.source_name)
		if not until or delivery_id(row.event_kind, row.source_name, epoch, row.device) != name:
			finish(name, "Skipped")
			return
		ttl = int((min(row.expires_at, until) - now_datetime()).total_seconds())
		if ttl < 1:
			finish(name, "Expired")
			return
		if device.get("transport") == "Expo":
			from onechat.workspace import native_message_push

			result = native_message_push.deliver(row.device, device, row.event_kind, min(ttl, 300))
		else:
			key, subscription = validate(json.loads(decrypt(device.encrypted_subscription)))
			if key != row.device:
				finish(name, "Skipped")
				return
			result = push_delivery.send(
				subscription,
				"message" if row.event_kind == "internal_message" else row.event_kind,
				min(ttl, 300),
			)
		if result == "expired":
			# Compare owner and ciphertext so renewal during a send is safe.
			frappe.db.delete(
				DEVICE,
				{
					"name": row.device,
					"user": row.user,
					"encrypted_subscription": device.encrypted_subscription,
				},
			)
		finish(name, STATES.get(result, "Unknown"))
	except Exception:
		frappe.db.rollback()
		finish(name, "Unknown")


def sweep():
	if not enabled():
		return
	now = now_datetime()
	# Bounded recovery, never resend Sending or Unknown.
	for row in frappe.get_all(
		DELIVERY,
		filters={"state": "Pending"},
		fields=["name", "expires_at"],
		order_by="creation asc",
		limit_page_length=100,
	):
		if row.expires_at <= now:
			frappe.db.sql(
				"update `tabOneChat Push Delivery` set state=%s, finished_at=%s where name=%s and state=%s",
				("Expired", now, row.name, "Pending"),
			)
		else:
			frappe.enqueue(
				"onechat.workspace.push_outbox.deliver",
				name=row.name,
				queue="short",
				timeout=30,
				enqueue_after_commit=True,
			)
	for row in frappe.get_all(
		DELIVERY,
		filters={"state": "Sending", "modified": ["<", add_to_date(now, minutes=-2)]},
		pluck="name",
		limit_page_length=100,
	):
		frappe.db.sql(
			"update `tabOneChat Push Delivery` set state=%s, finished_at=%s where name=%s and state=%s",
			("Unknown", now, row, "Sending"),
		)
	for name in frappe.get_all(
		DELIVERY,
		filters={"finished_at": ["<", add_to_date(now, days=-7)]},
		pluck="name",
		limit_page_length=200,
	):
		frappe.db.delete(DELIVERY, {"name": name})
	for name in frappe.get_all(
		DEVICE, filters={"expires_at": ["<", now]}, pluck="name", limit_page_length=100
	):
		frappe.db.delete(DEVICE, {"name": name, "expires_at": ["<", now]})
