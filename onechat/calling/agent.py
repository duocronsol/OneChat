"""Direct inbound staging calls: permission-scoped list, claim and controls."""
import frappe
from frappe import _
from frappe.utils import now_datetime, add_to_date, get_datetime, cint
from onechat.calling.ledger import CALL, FINAL, enabled, account_enabled, lock, control, close_media
from onechat.calling.meta import send
from onechat.calling.signaling import SignalError, MAX_BODY
from onechat.inbox import accounts, visibility
from onechat.workspace.session import require_app_user, can_read
from onechat.calling import reservations


def guard():
	require_app_user()


def visible(doc, user=None):
	from onechat.calling.route_access import visible as route_visible
	return route_visible(doc,user or frappe.session.user)


def require_visible(doc):
	if not doc or not visible(doc):
		frappe.throw(_("Call is not available."), frappe.PermissionError)


def public(doc):
	result={k: doc.get(k) for k in ("name", "contact", "account", "status", "agent", "started_at", "ended_at", "prepared", "queue_team", "queue_user", "queue_since", "answer_deadline", "queue_source", "handoff_count", "transfer_count", "last_handoff_at")}
	from onechat.calling.route_access import chat_access
	result["conversation_access"] = chat_access(doc,frappe.session.user)
	if not result["conversation_access"]:
		result["contact"] = None
	if frappe.conf.get("onechat_mobile_active_move_pilot") is True:
		from onechat.calling.mobile_move import capability
		result["can_move_handset"]=capability(doc,frappe.session.user)
	if doc.get("agent")==frappe.session.user and doc.get("status") in ("Connected","Held"):
		from onechat.calling import attended
		if attended.enabled() and attended.available():
			result["attended_enabled"]=True
			result["attended_phase"]=doc.get("attended_phase")
	return result


@frappe.whitelist()
def calls(contact=None):
	guard()
	if contact:
		visibility.check(contact)
	from onechat.calling import queue_redirect
	redirect_ready = queue_redirect.ready()
	now = now_datetime()
	fields=["name", "contact", "account", "status", "agent", "started_at", "ended_at", "prepared", "queue_team", "queue_user", "queue_since", "answer_deadline", "queue_source", "reservation_owner", "reservation_until", "last_transfer_agent", "handoff_count", "transfer_count", "last_handoff_at", *(["provider_accepted","queue_redirect_log"] if redirect_ready else [])]
	if frappe.conf.get("onechat_mobile_whatsapp_only_pilot") is True and frappe.db.has_column(CALL,"mobile_fallback_key"):
		fields.extend(f for f in ("mobile_fallback_key","provider_accepted") if f not in fields)
	rows = frappe.get_all(CALL, filters={"contact":contact} if contact else {
		"status":["in",["Ringing","Queued","Connected","Held"]],"creation":[">",add_to_date(now,hours=-2)]},
		fields=fields,order_by="creation desc",limit_page_length=100)
	if not contact:
		# Independent oldest-first personal cursor; merge without duplicates.
		personal=frappe.get_all(CALL,filters={"status":"Queued","queue_user":frappe.session.user,
			"answer_deadline":[">",now]},fields=fields,order_by="queue_since asc, name asc",limit_page_length=100)
		rows=list({row.name:row for row in [*personal,*rows]}.values())
	from onechat.calling.offers import may_answer
	out = []
	now = now_datetime()
	capacity_checked = False
	conflict = None
	switch_source = None
	switch_checked = False
	mixed_source=None
	mixed_checked=False
	from onechat.calling import mixed_switch
	from onechat.calling.inbound_switch import enabled as switch_enabled
	for row in rows:
		if not visible(row):
			continue
		item = public(row)
		item["reservation_state"] = reservations.public_state(row, frappe.session.user, now)
		item["directed_to_me"] = bool(row.queue_user==frappe.session.user and item["reservation_state"] in ("waiting","preparing","reserved","yours"))
		item["can_answer"] = False
		item["waiting_for_you"] = False
		if account_enabled(row.account) and item["reservation_state"] == "waiting":
			if not capacity_checked:
				conflict = reservations.capacity_conflict(frappe.session.user, "", now)
				capacity_checked = True
			if (not conflict or row.queue_user == frappe.session.user) and may_answer(row, frappe.session.user, now):
				item["can_answer"] = not conflict
				item["waiting_for_you"] = bool(conflict and row.queue_user == frappe.session.user)
		# Advisory only; exact device and held media are checked on reserve.
		item["can_hold_answer"] = False
		if item["waiting_for_you"] and switch_enabled(row.account):
			if not switch_checked:
				switch_checked = True
				active_rows=frappe.get_all(CALL,filters={"agent":frappe.session.user,"status":["in",["Connected","Held"]]},fields=["account","contact","agent_device_digest"],limit_page_length=2)
				if len(active_rows)==1 and active_rows[0].agent_device_digest:switch_source=active_rows[0]
			item["can_hold_answer"] = bool(switch_source and switch_source.account==row.account and switch_source.contact!=row.contact)
		item["can_hold_outbound_answer"] = False
		if item["waiting_for_you"] and mixed_switch.enabled(row.account):
			if not mixed_checked:
				mixed_checked=True
				from onechat.calling.outbound_attempts import DOCTYPE,LIVE
				active_out=frappe.get_all(DOCTYPE,filters={"agent":frappe.session.user,"status":["in",list(LIVE)]},fields=["account","contact","status"],limit_page_length=2)
				if len(active_out)==1 and active_out[0].status in ("Connected","Held"):mixed_source=active_out[0]
			item["can_hold_outbound_answer"]=bool(mixed_source and mixed_source.account==row.account and mixed_source.contact!=row.contact)
		if item["waiting_for_you"]:
			from onechat.calling.internal_pair import advisory
			item["can_hold_internal_answer"]=advisory(frappe.session.user,row.account)
		if frappe.conf.get("onechat_mobile_runtime_pilot") is True:
			from onechat.calling.mobile_browser import view as mobile_view
			if mobile_view(row,frappe.session.user):
				item["mobile_offer"]=True
				item["can_answer"]=True
				item["waiting_for_you"]=False
				item["can_hold_answer"]=False
				item["can_hold_outbound_answer"]=False
		item["can_redirect"] = bool(redirect_ready and queue_redirect.can_redirect(row, frappe.session.user, now, schema_ready=True))
		item["remaining_seconds"] = max(0, int((get_datetime(row.answer_deadline)-now).total_seconds())) if row.status in reservations.WAITING and row.answer_deadline else None
		item["wait_seconds"] = max(0, int((now - get_datetime(row.queue_since or row.started_at)).total_seconds())) if row.status in reservations.WAITING and (row.queue_since or row.started_at) else None
		out.append(item)
	result={"enabled":enabled(),"rows":out}
	if frappe.conf.get("onechat_mobile_runtime_pilot") is True or frappe.conf.get("onechat_mobile_dedicated_workers") is True:
		from onechat.calling.mobile_controls import rows as mobile_rows
		result["handset_calls"]=mobile_rows(frappe.session.user)
	return result


def account_for(doc):
	account = frappe.get_doc("OneChat Account", doc.account)
	if str(account.phone_id) != doc.phone_id:
		raise SignalError("Account changed.")
	return account


@frappe.whitelist(methods=["POST"])
def answer(name: str, sdp: str, reservation_token: str | None = None, device_token: str | None = None, held_name: str | None = None, held_transport: str = "inbound"):
	guard()
	if not enabled() or not isinstance(sdp, str) or len(sdp.encode()) > MAX_BODY or not sdp.startswith("v=0"):
		frappe.throw(_("Calling is unavailable."))
	# User lock before call lock; a live lease remains exclusive across tabs
	# and even if an administrator disables the reservation feature mid-attempt.
	user = frappe.session.user
	from onechat.calling import inbound_switch,mixed_switch
	if held_transport not in ("inbound","outbound","internal") or (held_transport!="inbound" and not held_name):inbound_switch.deny()
	switch=mixed_switch if held_transport=="outbound" else inbound_switch
	if held_transport=="internal":
		from onechat.calling import internal_pair
		switch=internal_pair
	original = switch.second(user,name,held_name,device_token) if held_name else None
	if not original:reservations.ensure_capacity(user, name)
	doc = lock(name)
	require_visible(doc)
	from onechat.calling.mobile_admission import require_legacy_parent
	require_legacy_parent(name)
	if frappe.conf.get("onechat_mobile_whatsapp_only_pilot") is True:
		from onechat.calling.mobile_route_policy import legacy_allowed
		if not legacy_allowed(doc):frappe.throw(_("This offer is routed to the handset."),frappe.PermissionError)
	if original:switch.candidate(original,doc,user)
	now = now_datetime()
	if not account_enabled(doc.account):
		frappe.throw(_("Calling is not enabled for this account."))
	if not reservations.is_waiting(doc, now) or not reservations.eligible_for_transfer(doc, user):
		frappe.throw(_("Call is no longer available."))
	from onechat.calling.direct_agent import target, eligible
	if target(doc) and not eligible(doc, user):
		frappe.throw(_("The direct agent is not available."), frappe.PermissionError)
	owner = reservations.active_owner(doc, now)
	if original or owner or reservations.required(doc.account):
		if not reservations.matches(doc, user, reservation_token, now) or not reservations.available_agent(user):
			frappe.throw(_("Your call reservation expired or is not available."))
	else:
		from onechat.calling.offers import may_answer
		if not may_answer(doc, user, now):
			frappe.throw(_("This call is currently offered to another agent."))
	from onechat.calling.native_offer_policy import lease_allows_device
	if not lease_allows_device(reservation_token, device_token):
		frappe.throw(_("Your call reservation belongs to another device."), frappe.PermissionError)
	return connect_locked(doc, sdp, user, device_token, original=original, held_transport=held_transport)


def connect_locked(doc, sdp, user, device_token, *, original=None, held_transport="inbound", native=False):
	"""Connect media only after the caller has locked and authorized this exact call."""
	from onechat.calling import inbound_switch, mixed_switch

	name = doc.name
	view = public if not native else (lambda row: {"status": row.status})
	if native and not doc.provider_accepted:
		frappe.throw(_("Call offer expired."), frappe.PermissionError)
	inbound_switch.bind(doc,device_token)
	meta_answer = frappe.cache().get_value("onechat:voice:answer:" + name)
	if not doc.provider_accepted and not meta_answer:
		frappe.throw(_("Call offer expired."))
	try:
		agent_answer = control(doc, "agent_offer", sdp).get("sdp")
		if not agent_answer:
			raise SignalError("No media answer.")
		# The queue deadline is hard at the start of provider acceptance. A
		# slow local media negotiation must not steal the IVR no-answer branch.
		if reservations.deadline(doc) and get_datetime(reservations.deadline(doc)) <= now_datetime():
			control(doc, "detach_agent")
			reservations.clear(doc)
			if native:
				doc.agent_device_digest = None
			doc.save(ignore_permissions=True)
			return {"error": _("Call answer deadline expired."), "call": view(doc)}
		if original:
			try:
				if held_transport == "outbound":
					mixed_switch.verify_outbound(original, user, device_token, admitting=True)
				elif held_transport == "internal":
					from onechat.calling import internal_pair
					internal_pair.verify_internal(original, user, device_token)
				else:
					inbound_switch.verify_held(original, user, device_token, now_datetime())
			except Exception:
				control(doc,"detach_agent")
				reservations.clear(doc)
				doc.agent_device_digest=None
				doc.save(ignore_permissions=True)
				return {"error": _("Original call hold could not be confirmed."), "call": view(doc)}
		if not doc.provider_accepted:
			send(account_for(doc), doc.call_id, "accept", meta_answer)
			doc.provider_accepted = 1
		resumed = control(doc, "resume")
		if (original or native) and (resumed.get("ok") is not True or control(doc, "status").get("held") is not False):
			raise SignalError("Call media not confirmed.")
	except Exception:
		# Cleanup peer on a failed accept; never leak upstream request/response bodies.
		from onechat.calling.ledger import terminate_media
		terminate_media(name)
		doc.status = "Failed"
		doc.ended_at = now_datetime()
		reservations.clear_waiting(doc)
		doc.save(ignore_permissions=True)
		return {"error": _("Unable to connect call."), "call": view(doc)}
	doc.agent = user
	doc.status = "Connected"
	doc.queue_since = None
	doc.accepted_at = doc.accepted_at or now_datetime()
	doc.agent_seen_at = now_datetime()
	doc.first_agent_at = doc.first_agent_at or doc.agent_seen_at
	doc.last_handoff_at = doc.agent_seen_at
	doc.handoff_count = cint(doc.handoff_count) + 1
	reservations.clear_waiting(doc)
	doc.save(ignore_permissions=True)
	user_row = frappe.db.get_value("OneChat User", {"user": user}, "name")
	if user_row:
		frappe.db.set_value("OneChat User", user_row, "last_voice_assigned_at", doc.agent_seen_at, update_modified=False)
	frappe.cache().delete_value("onechat:voice:answer:" + name)
	from onechat.calling.flow_assignment import schedule
	schedule(doc)
	return {"sdp": agent_answer, "call": view(doc)}


@frappe.whitelist(methods=["POST"])
def command(name: str, op: str, device_token: str | None = None):
	guard()
	from onechat.calling import inbound_switch
	if op not in ("hold", "resume", "hangup"):
		frappe.throw(_("Unsupported call action."))
	reservations.lock_user(frappe.session.user)
	doc = lock(name)
	require_visible(doc)
	if doc.agent != frappe.session.user:
		frappe.throw(_("Only the connected agent can control this call."), frappe.PermissionError)
	from onechat.calling.mobile_admission import require_legacy_parent
	require_legacy_parent(name)
	inbound_switch.check_token(doc,device_token)
	if doc.status in FINAL:
		return public(doc)
	if doc.status not in ("Connected","Held"):return public(doc)
	if op != "hangup" and getattr(doc,"attended_phase",None) in ("offered","preparing","commit","abort"):
		frappe.throw(_("Finish or cancel the attended transfer first."),frappe.PermissionError)
	if op == "hangup":
		hangup_locked(doc)
	elif account_enabled(doc.account):
		if op=="resume" and getattr(doc,"agent_device_digest",None):
			inbound_switch.resume(doc,frappe.session.user,device_token)
		inbound_switch.confirmed_hold(doc,op)
		doc.status = "Held" if op == "hold" else "Connected"
	doc.save(ignore_permissions=True)
	return public(doc)


def hangup_locked(doc):
	"""Record the existing authorized hangup while the caller holds the locks."""
	try:
		send(account_for(doc), doc.call_id, "terminate")
	except SignalError:
		pass
	close_media(doc.name)
	doc.status = "Completed"
	doc.ended_at = now_datetime()
	reservations.clear_waiting(doc)


@frappe.whitelist()
def ice_config():
	guard()
	from onechat.calling.settings import enabled_accounts
	if not any(accounts.can_use(name) for name in enabled_accounts()):
		return []
	from onechat.calling.turn import ice_servers
	return ice_servers(frappe.conf.get("onechat_voice_browser_stun"),
		frappe.conf.get("onechat_voice_browser_turn"), frappe.conf.get("onechat_voice_turn_secret"),
		frappe.session.user)


@frappe.whitelist(methods=["POST"])
def heartbeat(name: str, device_token: str | None = None):
	guard()
	doc = lock(name)
	require_visible(doc)
	if doc.agent != frappe.session.user:
		frappe.throw(_("Only the connected agent can refresh this call."), frappe.PermissionError)
	from onechat.calling.mobile_admission import require_legacy_parent
	moving=False
	if frappe.conf.get("onechat_mobile_active_move_pilot") is True:
		from onechat.calling import mobile_move
		move=frappe.db.get_value("OneChat Mobile Call Race",name,["move_json","browser_digest","agent"],as_dict=True) if mobile_move.schema() else None
		from onechat.calling.internal_signal_policy import matches
		moving=bool(move and move.move_json and move.agent==frappe.session.user and doc.agent_device_digest==move.browser_digest and matches(move.browser_digest,device_token))
	if not moving:require_legacy_parent(name)
	from onechat.calling.inbound_switch import check_token
	check_token(doc,device_token)
	if doc.status in ("Connected", "Held"):
		doc.agent_seen_at = now_datetime()
		doc.save(ignore_permissions=True)
		from onechat.calling.flow_assignment import schedule
		schedule(doc)
	return public(doc)


def route_destination(doc,user):
	from onechat.calling.route_access import destination_allowed
	return destination_allowed(doc,user)


def has_transfer_target(doc, team):
	from onechat.workspace.session import can_use_app
	members = frappe.get_all("OneChat Team Member", filters={"parenttype": "OneChat Team", "parent": team}, pluck="user")
	return any(user != frappe.session.user and can_use_app(user) and accounts.can_use(doc.account, user)
		and route_destination(doc,user)
		for user in members)


def transfer_choices(doc):
	from onechat.calling.ivr import team_allowed
	return [row.name for row in frappe.get_all("OneChat Team", fields=["name"], order_by="name", limit_page_length=200)
		if team_allowed(doc.account, row.name) and has_transfer_target(doc, row.name)]


@frappe.whitelist()
def teams(name: str):
	guard()
	doc = frappe.get_doc(CALL, name)
	require_visible(doc)
	if doc.agent != frappe.session.user or doc.status not in ("Connected", "Held") or not account_enabled(doc.account):
		return []
	return transfer_choices(doc)


@frappe.whitelist(methods=["POST"])
def transfer(name: str, team: str = None, target_user: str = None, device_token: str | None = None):
	guard()
	doc = lock(name)
	require_visible(doc)
	from onechat.calling.mobile_admission import require_legacy_parent
	require_legacy_parent(name)
	if doc.agent != frappe.session.user or doc.status not in ("Connected", "Held") or not account_enabled(doc.account):
		frappe.throw(_("You do not own this active call."), frappe.PermissionError)
	from onechat.calling.inbound_switch import check_token
	check_token(doc,device_token)
	transfer_locked(doc, team=team, target_user=target_user)
	return {"ok": True} if target_user else public(doc)


def transfer_locked(doc, *, team=None, target_user=None, confirm_detach=False):
	"""Reassign this already-authorized and locked provider leg."""
	from onechat.calling.ivr import team_allowed
	from onechat.calling.notify import incoming
	from onechat.calling.signaling import SignalError

	if getattr(doc,"attended_phase",None) in ("offered","preparing","commit","abort"):
		frappe.throw(_("Finish or cancel the attended transfer first."),frappe.PermissionError)
	if bool(team)==bool(target_user):
		frappe.throw(_("Select exactly one transfer destination."))
	if target_user:
		if not individual_transfer_allowed(doc,target_user):
			frappe.throw(_("Agent is unavailable."),frappe.PermissionError)
	else:
		if not team_allowed(doc.account, team):
			frappe.throw(_("Team is unavailable."))
		if not has_transfer_target(doc, team):
			frappe.throw(_("No other authorized agent in this team can receive the call."))
	detach = control(doc, "detach_agent")
	if confirm_detach:
		if not isinstance(detach, dict) or detach.get("ok") is not True:
			raise SignalError("Native transfer was not confirmed.")
		state = control(doc, "status")
		if not (isinstance(state, dict) and state.get("agent") == "absent"
			and state.get("caller") == "connected" and state.get("outbound") is False):
			raise SignalError("Native transfer was not confirmed.")
	doc.last_transfer_agent = doc.agent
	doc.assign_on_connect = 0
	doc.agent = None
	if getattr(doc,"agent_device_digest",None):doc.agent_device_digest=None
	doc.agent_seen_at = None
	doc.queue_team = team
	doc.queue_user = target_user or None
	doc.queue_since = now_datetime()
	doc.status = "Queued"
	doc.transfer_count = cint(doc.transfer_count) + 1
	reservations.set_deadline(doc, 120, now=doc.queue_since, source="Transfer")
	doc.save(ignore_permissions=True)
	incoming(doc)


def individual_transfer_allowed(doc,user):
    from onechat.calling.direct_agent import registered
    return bool(isinstance(user,str) and 0<len(user)<=140 and user!=doc.agent
        and registered(user,doc.account) and reservations.available_agent(user)
        and route_destination(doc,user))


@frappe.whitelist()
def transfer_destinations(name:str):
    guard()
    doc=frappe.get_doc(CALL,name)
    require_visible(doc)
    if doc.agent!=frappe.session.user or doc.status not in ("Connected","Held") or not account_enabled(doc.account):
        return {"agents":[],"teams":[]}
    return {"agents": allowed_transfer_agents(doc), "teams": transfer_choices(doc)}


def allowed_transfer_agents(doc, *, limit=200):
    users = frappe.get_all(
        "OneChat User", filters={"enabled": 1, "availability": "Available"}, fields=["user", "full_name"],
        order_by="full_name asc", limit_page_length=limit,
    )
    return [{"user": row.user, "label": row.full_name or row.user} for row in users if individual_transfer_allowed(doc, row.user)]
