"""Explicit customer-initiated callback invitations, scoped to one conversation."""

import json
import secrets

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, now_datetime

from onechat.calling import invitation_tracking as tracking
from onechat.calling import invite


def agent_allowed(account, contact, user):
	from onechat.calling.direct_agent import registered
	from onechat.inbox import visibility
	from onechat.workspace import numbers
	from onechat.workspace.session import can_read

	return bool(
		registered(user, account)
		and visibility.can_see(contact, user)
		and can_read("OneChat Contact", contact, user)
		and account not in numbers.hidden(user)
	)


def recipient_allowed(account, contact, user):
	from types import SimpleNamespace

	from onechat.calling.route_access import destination_allowed
	from onechat.workspace import numbers

	return bool(
		destination_allowed(SimpleNamespace(account=account, contact=contact), user)
		and account not in numbers.hidden(user)
	)


def scope(contact):
	from onechat.calling.outbound_preflight import scope as exact_scope
	from onechat.workspace.session import require, require_app_user

	require_app_user()
	if not isinstance(contact, str) or not 0 < len(contact) <= 140:
		frappe.throw(_("Invalid conversation."), frappe.PermissionError)
	account = frappe.db.get_value("OneChat Contact", contact, "whatsapp_account")
	a, number = exact_scope(account, contact)
	require("OneChat Message", "create")
	if not agent_allowed(a.name, contact, frappe.session.user):
		frappe.throw(_("Invitation is not available."), frappe.PermissionError)
	return a, number


def open_window(contact, account):
	from onechat.inbox import contact_accounts

	return any(
		r.account == account and contact_accounts.window_open(r) for r in contact_accounts.rows_of(contact)
	)


def team_allowed(account, contact, team):
	from onechat.calling.ivr import team_allowed as allowed
	from onechat.inbox import visibility

	return bool(
		team in visibility.teams_of(frappe.session.user)
		and allowed(account, team)
		and any(
			recipient_allowed(account, contact, u)
			for u in frappe.get_all(
				"OneChat Team Member", filters={"parent": team, "parenttype": "OneChat Team"}, pluck="user"
			)
		)
	)


def approved_templates(account):
	from onechat.whatsapp.accounts import graph

	try:
		result = graph(
			account,
			str(account.business_id) + "/message_templates",
			{"fields": "name,language,status,category,components", "limit": 100, "status": "APPROVED"},
		)
	except Exception:
		return []
	rows = []
	for t in result.get("data", []):
		if t.get("status") != "APPROVED" or t.get("category") != "UTILITY":
			continue
		components = t.get("components") or []
		if sorted(c.get("type", "") for c in components) != ["BODY", "BUTTONS"]:
			continue
		body = next(c.get("text") for c in components if c["type"] == "BODY")
		buttons = next(c.get("buttons") for c in components if c["type"] == "BUTTONS") or []
		if (
			not isinstance(body, str)
			or not body.strip()
			or len(body) > 1024
			or "{{" in body
			or len(buttons) != 1
			or str(buttons[0].get("type")).upper() != "VOICE_CALL"
		):
			continue
		button = buttons[0].get("text") or "Call now"
		if not isinstance(button, str) or not 0 < len(button) <= 20:
			continue
		name, language = t.get("name"), t.get("language")
		if not isinstance(name, str) or not isinstance(language, str):
			continue
		rows.append(
			{
				"value": name + "|" + language,
				"label": name + " (" + language + ")",
				"name": name,
				"language": language,
				"body": body,
				"button": button,
			}
		)
	return rows


def template_payload(number, chosen, token, ttl):
	if not tracking.valid_payload(token):
		raise ValueError("Invalid correlation")
	return {
		"messaging_product": "whatsapp",
		"recipient_type": "individual",
		"to": number,
		"type": "template",
		"template": {
			"name": chosen["name"],
			"language": {"code": chosen["language"]},
			"components": [
				{
					"type": "button",
					"sub_type": "voice_call",
					"index": "0",
					"parameters": [
						{"type": "ttl_minutes", "ttl_minutes": ttl},
						{"type": "payload", "payload": token},
					],
				}
			],
		},
	}


def send_scope(doc):
	if (
		doc.flags.onechat_direct_invitation
		and doc.flags.onechat_issue_writer
		and doc.type == "Outgoing"
		and doc.reference_doctype == "OneChat Conversation"
		and doc.reference_name == doc.issue_conversation
		and doc.issue_route_state == "Linked"
	):
		from onechat.inbox import issue_store as store

		row = store.read(doc.issue_conversation, frappe.session.user)
		return bool(
			row.assigned_to == frappe.session.user
			and row.issue_access_state == "Verified"
			and row.status != "Resolved"
			and row.contact == doc.whatsapp_contact
			and row.whatsapp_account == doc.whatsapp_account
			and frappe.flags.onechat_direct_invitation_scope
			== (frappe.session.user, row.name, doc.whatsapp_account, doc.to)
		)
	return bool(
		doc.flags.onechat_direct_invitation
		and doc.type == "Outgoing"
		and doc.reference_doctype == "OneChat Contact"
		and frappe.flags.onechat_direct_invitation_scope
		== (frappe.session.user, doc.reference_name, doc.whatsapp_account, doc.to)
	)


def send_template(doc):
	a, number = scope(doc.reference_name)
	spec = json.loads(doc.buttons)
	chosen = doc.flags.onechat_direct_template
	if (
		not send_scope(doc)
		or doc.whatsapp_account != a.name
		or doc.to != number
		or frappe.db.get_value("OneChat Contact", doc.reference_name, "opted_out")
	):
		frappe.throw(_("Template invitation is not permitted."), frappe.PermissionError)
	doc.notify(template_payload(number, chosen, spec["payload"], spec["ttl_minutes"]))
	doc.status = "Success"


@frappe.whitelist()
def options(contact: str):
	a, _number = scope(contact)
	enabled = invite.enabled_for(a.name) and tracking.enabled_for(a.name)
	user = frappe.session.user
	if not enabled:
		return {
			"enabled": False,
			"reason": "Enable call invitations and journey tracking in Calling settings.",
		}
	users = [{"value": user, "label": "Myself"}]
	for u in frappe.get_all("OneChat User", filters={"enabled": 1}, pluck="user", limit_page_length=200):
		if u != user and recipient_allowed(a.name, contact, u):
			users.append({"value": u, "label": frappe.db.get_value("User", u, "full_name") or u})
	from onechat.inbox import visibility

	teams = [{"value": t, "label": t} for t in visibility.teams_of(user) if team_allowed(a.name, contact, t)]
	window = open_window(contact, a.name)
	return {
		"enabled": True,
		"open_window": window,
		"templates": approved_templates(a) if not window else [],
		"opted_out": bool(frappe.db.get_value("OneChat Contact", contact, "opted_out")),
		"agents": users,
		"teams": teams,
		"user": user,
		"invitations": history(contact, a.name),
	}


def history(contact, account):
	from onechat.calling.ledger import CALL

	rows = frappe.get_all(
		tracking.DOCTYPE,
		filters={"contact": contact, "account": account},
		fields=[
			"name",
			"status",
			"expires_at",
			"creation",
			"requested_by",
			"target_agent",
			"target_team",
			"fallback_team",
			"message",
			"voice_call",
		],
		order_by="creation desc",
		limit_page_length=20,
	)
	for row in rows:
		if row.status == "Invited" and get_datetime(row.expires_at) <= now_datetime():
			row.status = "Expired"
		if row.voice_call:
			call = frappe.db.get_value(CALL, row.voice_call, ["status", "first_agent_at"], as_dict=True)
			if call:
				row["call_status"] = call.status
				if call.first_agent_at:
					row["connected"] = True
					row["response_seconds"] = max(
						0,
						int((get_datetime(call.first_agent_at) - get_datetime(row.creation)).total_seconds()),
					)
		if row.message:
			row["message_status"] = frappe.db.get_value("OneChat Message", row.message, "status")
		row["can_cancel"] = row.status == "Invited" and row.requested_by == frappe.session.user
	return rows


@frappe.whitelist(methods=["POST"])
def send(
	contact: str,
	body: str | None,
	ttl_minutes: str | int = 30,
	agent: str | None = None,
	team: str | None = None,
	confirm: str | None = None,
	mode: str = "native",
	template: str | None = None,
	fallback_team: str | None = None,
):
	a, number = scope(contact)
	if confirm != "SEND" or not invite.enabled_for(a.name) or not tracking.enabled_for(a.name):
		frappe.throw(_("Call invitation is unavailable."))
	if frappe.db.get_value("OneChat Contact", contact, "opted_out"):
		frappe.throw(_("An opted-in contact is required."))
	if not open_window(contact, a.name) and mode != "template":
		frappe.throw(_("Use an approved WhatsApp call template outside the message window."))
	try:
		ttl = int(ttl_minutes)
	except (ValueError, TypeError):
		frappe.throw(_("Invalid invitation validity."))
	if not 5 <= ttl <= 1440 or mode not in ("native", "link", "template"):
		frappe.throw(_("Invalid invitation settings."))
	if team:
		if agent or not team_allowed(a.name, contact, team):
			frappe.throw(_("Team is unavailable."), frappe.PermissionError)
	else:
		agent = agent or frappe.session.user
		if not recipient_allowed(a.name, contact, agent):
			frappe.throw(_("Agent is unavailable."), frappe.PermissionError)
	if fallback_team and (not agent or not team_allowed(a.name, contact, fallback_team)):
		frappe.throw(_("Fallback team is unavailable."), frappe.PermissionError)
	label = "Call now"
	if agent:
		first = (frappe.db.get_value("User", agent, "first_name") or "").strip()
		if first:
			label = ("Call " + first)[:20]
	chosen = None
	if mode == "template":
		chosen = next((t for t in approved_templates(a) if t["value"] == template), None)
		if not chosen:
			frappe.throw(_("Choose an approved call template."))
		body = chosen["body"]
		label = chosen["button"]
	spec = {"type": "voice_call", "button": label, "ttl_minutes": ttl}
	invite.payload(body, spec)
	# Short shared throttle prevents rapid double sends; never retry ambiguous POST automatically.
	key = "onechat:manual-invite:" + tracking.digest(a.name + "\n" + contact)
	cache = frappe.cache()
	if not cache.set(cache.make_key(key), "1", ex=15, nx=True):
		frappe.throw(_("An invitation was just attempted. Check the conversation before retrying."))
	token = "ocj_" + secrets.token_hex(24)
	rec = frappe.get_doc(
		{
			"doctype": tracking.DOCTYPE,
			"invitation_key": tracking.digest(token),
			"payload_digest": tracking.digest(token),
			"account": a.name,
			"contact": contact,
			"requested_by": frappe.session.user,
			"target_agent": agent,
			"target_team": team,
			"fallback_team": fallback_team,
			"expires_at": add_to_date(now_datetime(), minutes=ttl),
			"status": "Preparing",
		}
	)
	rec.flags.onechat_invitation_write = True
	rec.insert(ignore_permissions=True)
	spec["payload"] = token
	if mode == "link":
		# Use the provider's verified business number, never customer/agent supplied URL.
		import re

		from onechat.calling.outbound_contract import destination
		from onechat.whatsapp.accounts import graph

		business = destination(
			re.sub(
				r"[^0-9]",
				"",
				graph(a, str(a.phone_id), {"fields": "display_phone_number"}).get("display_phone_number")
				or "",
			)
		)
		spec = {
			"type": "cta_url",
			"button": label,
			"url": "https://wa.me/call/" + business + "?biz_payload=" + token,
		}
	doc = frappe.get_doc(
		{
			"doctype": "OneChat Message",
			"type": "Outgoing",
			"message_type": "Template" if chosen else "Manual",
			"source": "Agent",
			"content_type": "interactive",
			"whatsapp_account": a.name,
			"to": number,
			"reference_doctype": "OneChat Contact",
			"reference_name": contact,
			"message": body,
			"buttons": json.dumps(spec),
		}
	)
	doc.flags.onechat_direct_invitation = True
	if chosen:
		doc.flags.onechat_direct_template = chosen
		local = frappe.get_all(
			"WhatsApp Templates",
			filters={
				"whatsapp_account": a.name,
				"language_code": chosen["language"],
				"template_name": chosen["name"],
			},
			pluck="name",
			limit_page_length=2,
		)
		if len(local) == 1:
			doc.template = local[0]
	else:
		invite.validate_message(doc)
	frappe.db.savepoint("direct_invitation_send")
	previous = frappe.flags.onechat_direct_invitation_scope
	frappe.flags.onechat_direct_invitation_scope = (frappe.session.user, contact, a.name, number)
	try:
		doc.insert()
		if not doc.message_id or doc.status != "Success":
			raise ValueError("Unconfirmed")
	except Exception:
		frappe.db.rollback(save_point="direct_invitation_send")
		tracking.mark(rec, "Failed")
		return {
			"status": "native_unsupported"
			if doc.flags.onechat_invitation_provider_code == 131009
			else "unconfirmed",
			"reference": rec.name,
		}
	finally:
		frappe.flags.onechat_direct_invitation_scope = previous
	tracking.mark(rec, "Invited", doc.name)
	return {"status": "sent", "reference": rec.name, "message": doc.name}


def send_issue(issue, body):
	"""Trusted owner-only native CTA; never use contact-wide visibility."""
	from onechat.automation import engine
	from onechat.calling.direct_agent import registered
	from onechat.calling.issue_destination import contact_number
	from onechat.inbox import issue_store as store

	user = frappe.session.user
	store.lock_contact(issue.contact, issue.whatsapp_account)
	row = store.read(issue.name, user, lock=True)
	account = row.whatsapp_account
	if (
		row.issue_access_state != "Verified"
		or row.status == "Resolved"
		or row.assigned_to != user
		or not registered(user, account)
		or not invite.enabled_for(account)
		or not tracking.enabled_for(account)
		or not open_window(row.contact, account)
	):
		store.deny()
	number = contact_number(account, row.contact)
	if not number:
		store.deny()
	ttl = 30
	spec = {"type": "voice_call", "button": "Call now", "ttl_minutes": ttl}
	invite.payload(body, spec)
	cache = frappe.cache()
	key = "onechat:manual-issue-invite:" + tracking.digest(account + "\n" + row.name)
	if not cache.set(cache.make_key(key), "1", ex=15, nx=True):
		frappe.throw(_("An invitation was just attempted. Check the conversation before retrying."))
	token = "ocj_" + secrets.token_hex(24)
	rec = frappe.get_doc(
		{
			"doctype": tracking.DOCTYPE,
			"invitation_key": tracking.digest(token),
			"payload_digest": tracking.digest(token),
			"account": account,
			"contact": row.contact,
			"issue_conversation": row.name,
			"requested_by": user,
			"target_agent": user,
			"expires_at": add_to_date(now_datetime(), minutes=ttl),
			"status": "Preparing",
		}
	)
	rec.flags.onechat_invitation_write = True
	rec.insert(ignore_permissions=True)
	spec["payload"] = token
	doc = frappe.get_doc(
		{
			"doctype": store.MESSAGE,
			"type": "Outgoing",
			"message_type": "Manual",
			"source": "Agent",
			"content_type": "interactive",
			"whatsapp_contact": row.contact,
			"whatsapp_account": account,
			"to": number,
			"reference_doctype": store.ISSUE,
			"reference_name": row.name,
			"issue_conversation": row.name,
			"issue_route_state": "Linked",
			"message": body,
			"buttons": json.dumps(spec),
		}
	)
	doc.flags.onechat_direct_invitation = True
	doc.flags.onechat_issue_writer = True
	frappe.db.savepoint("direct_issue_invitation_send")
	previous = frappe.flags.onechat_direct_invitation_scope
	frappe.flags.onechat_direct_invitation_scope = (user, row.name, account, number)
	try:
		doc.insert(ignore_permissions=True)
		if not doc.message_id or doc.status != "Success":
			raise ValueError("Unconfirmed")
	except Exception:
		frappe.db.rollback(save_point="direct_issue_invitation_send")
		tracking.mark(rec, "Failed")
		return {
			"status": "native_unsupported"
			if doc.flags.onechat_invitation_provider_code == 131009
			else "unconfirmed",
			"reference": rec.name,
		}
	finally:
		frappe.flags.onechat_direct_invitation_scope = previous
	tracking.mark(rec, "Invited", doc.name)
	engine.stop_for_issue_agent(row.name)
	frappe.db.set_value(
		store.ISSUE,
		row.name,
		{
			"issue_last_message_at": doc.creation,
			"agent_replies": int(frappe.db.get_value(store.ISSUE, row.name, "agent_replies") or 0) + 1,
		},
		update_modified=False,
	)
	return {"status": "sent", "reference": rec.name, "message": doc.name}


@frappe.whitelist(methods=["POST"])
def cancel(contact: str, reference: str):
	a, _number = scope(contact)
	row = frappe.get_doc(tracking.DOCTYPE, reference, for_update=True)
	if row.contact != contact or row.account != a.name or row.requested_by != frappe.session.user:
		frappe.throw(_("Invitation unavailable."), frappe.PermissionError)
	if row.status != "Invited":
		return {"status": row.status}
	tracking.mark(row, "Cancelled")
	return {"status": "Cancelled"}


def resolve(call):
	"""Only an authenticated, claimed invitation can direct an inbound call."""
	from onechat.calling import reservations
	from onechat.calling.direct_agent import eligible

	name = getattr(call, "call_invitation", None)
	if (
		not isinstance(name, str)
		or not name
		or not tracking.enabled_for(call.account)
		or not invite.enabled_for(call.account)
	):
		return None
	row = frappe.db.get_value(
		tracking.DOCTYPE,
		name,
		[
			"account",
			"contact",
			"voice_call",
			"status",
			"expires_at",
			"target_agent",
			"target_team",
			"fallback_team",
			"issue_conversation",
		],
		as_dict=True,
	)
	if (
		not row
		or row.account != call.account
		or row.contact != call.contact
		or row.voice_call != call.name
		or row.status != "Claimed"
		or get_datetime(row.expires_at) <= now_datetime()
	):
		return None
	if getattr(row, "issue_conversation", None):
		from onechat.inbox import issue_store as store

		issue = frappe.db.get_value(store.ISSUE, row.issue_conversation, store.FIELDS, as_dict=True)
		if (
			not issue
			or issue.status == "Resolved"
			or issue.assigned_to != row.target_agent
			or (issue.contact, issue.whatsapp_account) != (call.contact, call.account)
			or not store.allowed(issue, row.target_agent)
		):
			return None
	if (
		row.target_agent
		and eligible(call, row.target_agent)
		and recipient_allowed(call.account, call.contact, row.target_agent)
	):
		conflict = reservations.capacity_conflict(row.target_agent, call.name, now_datetime())
		if not conflict:
			return {"agent": row.target_agent}
		from onechat.calling.inbound_switch import enabled

		if conflict == "active" and enabled(call.account):
			return {"agent": row.target_agent}
	team = row.target_team or getattr(row, "fallback_team", None)
	if team and team_ready(call, team):
		return {"team": team}
	return None


def team_ready(call, team):
	from onechat.calling import reservations
	from onechat.calling.direct_agent import registered
	from onechat.calling.ivr import team_allowed as allowed

	if not team or not allowed(call.account, team):
		return False
	members = frappe.get_all(
		"OneChat Team Member", filters={"parent": team, "parenttype": "OneChat Team"}, pluck="user"
	)
	return any(
		registered(u, call.account)
		and reservations.available_agent(u)
		and recipient_allowed(call.account, call.contact, u)
		and not reservations.capacity_conflict(u, call.name, now_datetime())
		for u in members
	)


def wait_then_fallback(name):
	"""Use normal IVR on no answer; never steal an answered or terminated call."""
	import time

	from onechat.calling import frozen, queues
	from onechat.calling.conversation_episode import schedule
	from onechat.calling.ledger import clear_waiting, lock

	deadline = time.monotonic() + 75
	while time.monotonic() < deadline:
		doc = lock(name)
		if not doc or doc.status != "Queued" or doc.queue_source != "Invitation" or doc.first_agent_at:
			frappe.db.rollback()
			return
		if doc.answer_deadline and get_datetime(doc.answer_deadline) > now_datetime():
			frappe.db.rollback()
			time.sleep(1)
			continue
		if doc.queue_user and doc.call_invitation:
			team = frappe.db.get_value(tracking.DOCTYPE, doc.call_invitation, "fallback_team")
			if team and team_ready(doc, team):
				from onechat.calling.notify import incoming
				from onechat.calling.reservations import set_deadline

				doc.queue_user = None
				doc.queue_team = team
				doc.queue_since = now_datetime()
				doc.invitation_outcome = "Agent timeout; fallback team"
				set_deadline(doc, 30, now=doc.queue_since, source="Invitation")
				doc.save(ignore_permissions=True)
				incoming(doc)
				schedule(doc, name)
				frappe.db.commit()
				continue
		clear_waiting(doc)
		doc.queue_user = None
		doc.queue_team = None
		doc.queue_since = None
		if doc.ivr_frozen_graph:
			doc.status = "IVR"
			doc.invitation_outcome = "No answer; fallback IVR"
			doc.save(ignore_permissions=True)
			queues.enqueue_ivr(name)
		else:
			doc.status = "Missed"
			doc.ended_at = now_datetime()
			doc.invitation_outcome = "No answer; no fallback"
			frozen.clear(doc)
			doc.save(ignore_permissions=True)
			frappe.enqueue(
				"onechat.calling.ledger.terminate_media", name=name, queue="short", enqueue_after_commit=True
			)
		schedule(doc, name)
		frappe.db.commit()
		return
