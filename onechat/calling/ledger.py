"""Call event intake for the explicitly enabled direct-call staging path.

No live voice activation on install. Never log incoming SDP or keypad values.
Only strict account+full-number matches are attached to conversations.
"""

import hashlib
import re
import time

import frappe
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

from onechat.calling import frozen, queues
from onechat.calling.client import request_voice
from onechat.calling.meta import verify_account_signature
from onechat.calling.reservations import clear_waiting, set_deadline
from onechat.calling.signaling import SignalError, normalize

CALL = "OneChat Voice Call"
ACCOUNT = "OneChat Account"
CONTACT = "OneChat Contact"
FINAL = {"Completed", "Missed", "Rejected", "Failed"}


def enabled():
	from onechat.calling.settings import enabled_accounts

	return bool(enabled_accounts())


def account_enabled(name):
	from onechat.calling.settings import account_enabled as configured

	return configured(name)


def call_key(account, call_id):
	return hashlib.sha256(f"{account}\n{call_id}".encode()).hexdigest()


def exact_contact(account, peer):
	# Do not guess contacts by the last 10 digits, BSUID or another account.
	if not re.fullmatch(r"[0-9]{7,15}", peer):
		return None
	rows = frappe.get_all(
		CONTACT,
		filters={"wa_number": peer, "channel": "WhatsApp", "whatsapp_account": account, "disable": 0},
		pluck="name",
		limit_page_length=2,
	)
	return rows[0] if len(rows) == 1 else None


def accept_change(value, waba_id, raw, header):
	phone = str((value.get("metadata") or {}).get("phone_number_id") or "")
	if not phone or not waba_id:
		return
	accounts = frappe.get_all(
		ACCOUNT,
		filters={"phone_id": phone, "business_id": str(waba_id), "channel": "WhatsApp", "status": "Active"},
		pluck="name",
		limit_page_length=2,
	)
	if len(accounts) != 1:
		return
	account = frappe.get_doc(ACCOUNT, accounts[0])
	if not verify_account_signature(account.get_password("app_secret", raise_exception=False), raw, header):
		return
	# Same verified Meta account/signature, separate business-initiated
	# attempts. Never route outbound callbacks into inbound IVR or offers.
	calls = value.get("calls")
	calls = calls if isinstance(calls, list) else []
	if value.get("statuses") or any(
		isinstance(row, dict) and row.get("direction") == "BUSINESS_INITIATED" for row in calls
	):
		from onechat.calling.outbound_attempts import record_change

		record_change(account.name, phone, value, verified_business_id=str(waba_id))
	inbound = {
		**value,
		"calls": [
			row for row in calls if isinstance(row, dict) and row.get("direction") != "BUSINESS_INITIATED"
		],
	}
	for event in normalize({"field": "calls", "value": inbound}, phone):
		if event.direction != "USER_INITIATED":
			continue
		if account_enabled(account.name) or (
			event.event in ("terminate", "reject", "failed", "missed")
			and frappe.db.exists(CALL, call_key(account.name, event.call_id))
		):
			record(account.name, event)


def lock(name):
	rows = frappe.db.sql("select name from `tabOneChat Voice Call` where name=%s for update", (name,))
	return frappe.get_doc(CALL, name, for_update=True) if rows else None


def record(account, event):
	name = call_key(account, event.call_id)
	# Deterministic primary key is a durable dedupe boundary. Lock existing rows.
	doc = lock(name)
	if not doc:
		doc = frappe.get_doc(
			{
				"doctype": CALL,
				"name": name,
				"call_key": name,
				"account": account,
				"call_id": event.call_id,
				"phone_id": event.phone_id,
				"peer": event.peer,
				"contact": exact_contact(account, event.caller_number or event.peer),
				"status": "Ringing",
				"started_at": now_datetime(),
			}
		)
		doc.insert(ignore_permissions=True, ignore_if_duplicate=True)
		doc = lock(name)
		if not doc:
			raise SignalError("Call ledger unavailable.")
	if doc.status in FINAL or doc.peer != event.peer:
		return
	if event.event in ("terminate", "reject", "failed", "missed"):
		doc.status = (
			("Completed" if doc.accepted_at else "Missed")
			if event.event == "terminate"
			else {"reject": "Rejected", "failed": "Failed", "missed": "Missed"}[event.event]
		)
		if event.event == "terminate" and event.termination_status == "FAILED":
			doc.status = "Failed"
			if not doc.failure_stage:
				doc.failure_stage = "provider_terminated_failed"
		elif (
			event.event == "terminate"
			and doc.accepted_at
			and not doc.first_agent_at
			and not doc.ivr_first_prompt_at
		):
			if getattr(doc, "queue_source", None) == "Invitation":
				doc.status = "Missed"
			else:
				doc.status = "Failed"
				if not doc.failure_stage:
					doc.failure_stage = "ended_before_ivr_audio"
		frozen.clear(doc)
		if doc.offer_received and not doc.prepared and not doc.failure_stage:
			doc.failure_stage = "ended_before_preparation"
		doc.ended_at = now_datetime()
		clear_waiting(doc)
		doc.save(ignore_permissions=True)
		frappe.cache().delete_value("onechat:voice:answer:" + name)
		frappe.cache().delete_value("onechat:voice:offer:" + name)
		frappe.enqueue(
			"onechat.calling.ledger.close_media", name=name, enqueue_after_commit=True, queue="short"
		)
		from onechat.calling.conversation_episode import schedule

		schedule(doc, name)
		return
	if event.event == "connect" and event.sdp_type == "offer" and event.sdp and not doc.offer_received:
		# Ephemeral SDP only; don't persist it in the ledger or pass it as job arguments.
		frappe.cache().set_value("onechat:voice:offer:" + name, event.sdp, expires_in_sec=90)
		doc.offer_received = 1
		# The connect event may carry an explicit phone number that was
		# missing from the initial ringing event. Never replace a contact
		# already attached to the call or guess from an opaque identifier.
		if not doc.contact and event.caller_number:
			doc.contact = exact_contact(account, event.caller_number)
		if getattr(event, "cta_payload", ""):
			from onechat.calling.invitation_tracking import claim

			# Only a signed, exact manual issue invitation may identify an ambiguous contact.
			# Otherwise ordinary inbound contact matching and IVR gates are unchanged.
			doc.call_invitation = claim(doc, event)
			doc.invitation_outcome = "Correlated" if doc.call_invitation else "Correlation rejected"
		if not getattr(doc, "invitation_outcome", None):
			doc.invitation_outcome = "No correlation payload"
		doc.save(ignore_permissions=True)
		# A signed inbound offer may enter public IVR even without a matched
		# contact. Agent queues and customer-specific effects stay gated.
		queues.enqueue_prepare(name)
	# Do not race an unprepared call with an optional Inbox writer.
	# The prepared/terminal ledger state schedules projection instead.
	if event.event in ("ringing", "connect") and getattr(doc, "prepared", False):
		from onechat.calling.conversation_episode import schedule

		schedule(doc, name)


def control(doc, op, sdp=None, prompt=None):
	return request_voice(frappe.local.site, doc.phone_id, doc.call_id, op, sdp, prompt)


def close_media(name):
	doc = frappe.get_doc(CALL, name)
	try:
		control(doc, "close")
	except SignalError:
		# Sidecar expiry is a second cleanup boundary.
		pass


def preparation_lock(name):
	"""Retry only the read/lock preflight, before any media/provider operation.

	MariaDB snapshot conflicts (1020) are translated to QueryDeadlockError
	by Frappe, but its worker does not retry that wrapper exception.
	This dedicated job owns its transaction; a fresh transaction is required.
	"""
	for attempt in range(4):
		try:
			if not enabled():
				return None
			doc = lock(name)
			if not doc or not account_enabled(doc.account) or doc.status != "Ringing" or doc.prepared:
				return None
			return doc
		except (frappe.QueryDeadlockError, frappe.QueryTimeoutError):
			frappe.db.rollback()
			if attempt == 3:
				raise
			time.sleep(0.05 * (attempt + 1))


def prepare(name):
	from onechat.calling.meta import send

	doc = preparation_lock(name)
	if not doc:
		return
	offer = frappe.cache().get_value("onechat:voice:offer:" + name)
	if not offer:
		doc.status = "Failed"
		doc.failure_stage = "offer_expired"
		doc.ended_at = now_datetime()
		clear_waiting(doc)
		doc.save(ignore_permissions=True)
		from onechat.calling.conversation_episode import schedule

		schedule(doc, name)
		return
	stage = "routing"
	try:
		account = frappe.get_doc(ACCOUNT, doc.account)
		if str(account.phone_id) != doc.phone_id:
			raise SignalError("Account changed.")
		from onechat.calling.invitation_route import resolve
		from onechat.calling.ivr import configured_flow, snapshot

		routed = resolve(doc)
		from onechat.calling.direct_invitation import resolve as direct_route

		direct = direct_route(doc)
		if routed:
			root, flows = routed
		else:
			try:
				root = configured_flow(doc.account)
				flows = snapshot(doc.account, root) if root else None
			except (ValueError, frappe.PermissionError):
				if not direct:
					raise
				root, flows = None, None
		from onechat.calling.unified import PREFIX

		if not direct and (not root or not root.startswith(PREFIX)):
			raise SignalError("Select an active native calling flow.")
		doc.ivr_frozen_graph = frozen.pack(root, flows) if root else None
		stage = "media_negotiation"
		answer = control(doc, "caller_offer", offer).get("sdp")
		if not isinstance(answer, str) or not answer.startswith("v=0"):
			raise SignalError("No valid media answer.")
		stage = "provider_pre_accept"
		send(account, doc.call_id, "pre_accept", answer)
		if root or direct:
			stage = "provider_accept"
			send(account, doc.call_id, "accept", answer)
			doc.provider_accepted = 1
			doc.invitation_routed = int(bool(routed or direct))
			if direct:
				doc.invitation_outcome = "Direct agent" if direct.get("agent") else "Direct team"
			elif routed:
				doc.invitation_outcome = "Invitation flow"
			elif getattr(doc, "call_invitation", None):
				doc.invitation_outcome = "Destination unavailable"
			doc.accepted_at = now_datetime()
			if root:
				doc.unified_flow = root[len(PREFIX) :]
				doc.ivr_revision = flows[root].get("published_version")
			if direct:
				from onechat.calling import reservations

				doc.status = "Queued"
				doc.queue_user = direct.get("agent")
				doc.queue_team = direct.get("team")
				doc.queue_since = now_datetime()
				reservations.set_deadline(doc, 30, now=doc.queue_since, source="Invitation")
				frappe.enqueue(
					"onechat.calling.direct_invitation.wait_then_fallback",
					name=name,
					queue=queues.ivr_queue(),
					timeout=90,
					enqueue_after_commit=True,
				)
			else:
				doc.status = "IVR"
				stage = "ivr_enqueue"
				queues.enqueue_ivr(name)
		doc.prepared = 1
		doc.failure_stage = None
	except Exception:
		doc.status = "Failed"
		doc.failure_stage = stage
		doc.ended_at = now_datetime()
		clear_waiting(doc)
		frozen.clear(doc)
		terminate_media(name)
	finally:
		frappe.cache().delete_value("onechat:voice:offer:" + name)
	doc.save(ignore_permissions=True)
	from onechat.calling.conversation_episode import schedule

	schedule(doc, name)
	if (
		doc.status == "Ringing"
		or (doc.status == "Queued" and getattr(doc, "queue_source", None) == "Invitation")
	) and doc.prepared:
		from onechat.calling.notify import incoming

		incoming(doc)


def expire_calls():
	"""Bound stale staging entries and release media; disabled on normal sites."""
	if not frappe.db.table_exists(CALL):
		return
	now = now_datetime()
	cutoff = add_to_date(now, minutes=-3)
	rows = frappe.get_all(
		CALL,
		filters={"status": ["in", ["Ringing", "IVR"]], "creation": ["<", cutoff]},
		pluck="name",
		limit_page_length=100,
	)
	rows += frappe.get_all(
		CALL, filters={"status": "Queued", "queue_since": ["<", cutoff]}, pluck="name", limit_page_length=100
	)
	rows += frappe.get_all(
		CALL,
		filters={"status": "Ringing", "answer_deadline": ["<=", now]},
		pluck="name",
		limit_page_length=100,
	)
	rows += frappe.get_all(
		CALL,
		filters={"status": "Queued", "queue_source": "Transfer", "answer_deadline": ["<=", now]},
		pluck="name",
		limit_page_length=100,
	)
	for name in dict.fromkeys(rows):
		doc = lock(name)
		expired = bool(
			doc
			and doc.answer_deadline
			and get_datetime(doc.answer_deadline) <= now
			and (doc.status == "Ringing" or (doc.status == "Queued" and doc.queue_source == "Transfer"))
		)
		if doc and (
			expired
			or (doc.status in ("Ringing", "IVR") and get_datetime(doc.creation) < cutoff)
			or (doc.status == "Queued" and doc.queue_since and get_datetime(doc.queue_since) < cutoff)
		):
			if doc.status == "Ringing" and doc.offer_received and not doc.prepared and not doc.failure_stage:
				doc.failure_stage = "preparation_timeout"
			frozen.clear(doc)
			doc.status = "Missed"
			doc.ended_at = now_datetime()
			clear_waiting(doc)
			doc.save(ignore_permissions=True)
			frappe.cache().delete_value("onechat:voice:offer:" + name)
			frappe.cache().delete_value("onechat:voice:answer:" + name)
			frappe.enqueue(
				"onechat.calling.ledger.terminate_media", name=name, enqueue_after_commit=True, queue="short"
			)
			from onechat.calling.conversation_episode import schedule

			schedule(doc, name)
		frappe.db.commit()


def terminate_media(name):
	from onechat.calling.meta import send

	doc = frappe.get_doc(CALL, name)
	try:
		account = frappe.get_doc(ACCOUNT, doc.account)
		if str(account.phone_id) == doc.phone_id:
			send(account, doc.call_id, "terminate")
	except Exception:
		pass
	close_media(name)


def expire_abandoned():
	if not frappe.db.table_exists(CALL):
		return
	cutoff = add_to_date(now_datetime(), minutes=-2)
	rows = frappe.get_all(
		CALL,
		filters={"status": ["in", ["Connected", "Held"]], "agent_seen_at": ["<", cutoff]},
		pluck="name",
		limit_page_length=100,
	)
	for name in rows:
		doc = lock(name)
		if (
			doc
			and doc.status in ("Connected", "Held")
			and doc.agent_seen_at
			and get_datetime(doc.agent_seen_at) < cutoff
		):
			doc.status = "Failed"
			doc.ended_at = now_datetime()
			clear_waiting(doc)
			doc.save(ignore_permissions=True)
			frappe.enqueue(
				"onechat.calling.ledger.terminate_media", name=name, enqueue_after_commit=True, queue="short"
			)
		frappe.db.commit()
