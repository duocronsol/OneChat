"""Direct inbound staging calls: permission-scoped list, claim and controls."""
import frappe
from frappe import _
from frappe.utils import now_datetime, add_to_date
from onechat.calling.ledger import CALL, FINAL, enabled, account_enabled, lock, control, close_media
from onechat.calling.meta import send
from onechat.calling.signaling import SignalError, MAX_BODY
from onechat.inbox import accounts, visibility
from onechat.workspace.session import require_app_user, can_read


def guard():
	require_app_user()


def visible(doc, user=None):
	team = getattr(doc, "queue_team", None)
	if user is None:
		# Keep the normal session path, including existing Frappe permission hooks.
		return bool(doc.contact and accounts.can_use(doc.account)
			and (not team or team in visibility.teams_of(frappe.session.user))
			and visibility.can_see(doc.contact) and can_read("OneChat Contact", doc.contact))
	return bool(doc.contact and accounts.can_use(doc.account, user)
		and (not team or team in visibility.teams_of(user))
		and visibility.can_see(doc.contact, user) and can_read("OneChat Contact", doc.contact, user))


def require_visible(doc):
	if not doc or not visible(doc):
		frappe.throw(_("Call is not available."), frappe.PermissionError)


def public(doc):
	return {k: doc.get(k) for k in ("name", "contact", "account", "status", "agent", "started_at", "ended_at", "prepared", "queue_team")}


@frappe.whitelist()
def calls(contact=None):
	guard()
	if contact:
		visibility.check(contact)
	rows = frappe.get_all(CALL, filters={"contact": contact} if contact else {
		"status": ["in", ["Ringing", "Queued", "Connected", "Held"]], "creation": [">", add_to_date(now_datetime(), hours=-2)]},
		fields=["name", "contact", "account", "status", "agent", "started_at", "ended_at", "prepared", "queue_team", "queue_since"],
		order_by="creation desc", limit_page_length=100)
	from onechat.calling.offers import may_answer
	out = []
	for row in rows:
		if not visible(row):
			continue
		item = public(row)
		item["can_answer"] = bool(account_enabled(row.account) and row.prepared and row.status in ("Ringing", "Queued") and may_answer(row, frappe.session.user))
		out.append(item)
	return {"enabled": enabled(), "rows": out}


def account_for(doc):
	account = frappe.get_doc("OneChat Account", doc.account)
	if str(account.phone_id) != doc.phone_id:
		raise SignalError("Account changed.")
	return account


@frappe.whitelist(methods=["POST"])
def answer(name: str, sdp: str):
	guard()
	if not enabled() or not isinstance(sdp, str) or len(sdp.encode()) > MAX_BODY or not sdp.startswith("v=0"):
		frappe.throw(_("Calling is unavailable."))
	# Lock the agent before a call row, and use a current (locking) read rather
	# than an earlier transaction snapshot when enforcing one active call.
	frappe.db.sql("select name from `tabUser` where name=%s for update", (frappe.session.user,))
	active = frappe.db.sql("select name from `tabOneChat Voice Call` where agent=%s and status in ('Connected','Held') for update",
		(frappe.session.user,))
	if active:
		frappe.throw(_("Finish your current call first."))
	doc = lock(name)
	require_visible(doc)
	if not account_enabled(doc.account):
		frappe.throw(_("Calling is not enabled for this account."))
	if doc.status not in ("Ringing", "Queued") or not doc.prepared or doc.agent:
		frappe.throw(_("Call is no longer available."))
	from onechat.calling.offers import may_answer
	if not may_answer(doc, frappe.session.user):
		frappe.throw(_("This call is currently offered to another agent."))
	meta_answer = frappe.cache().get_value("onechat:voice:answer:" + name)
	if not doc.provider_accepted and not meta_answer:
		frappe.throw(_("Call offer expired."))
	try:
		agent_answer = control(doc, "agent_offer", sdp).get("sdp")
		if not agent_answer:
			raise SignalError("No media answer.")
		if not doc.provider_accepted:
			send(account_for(doc), doc.call_id, "accept", meta_answer)
			doc.provider_accepted = 1
		control(doc, "resume")
	except Exception:
		# Cleanup peer on a failed accept; never leak upstream request/response bodies.
		from onechat.calling.ledger import terminate_media
		terminate_media(name)
		doc.status = "Failed"
		doc.ended_at = now_datetime()
		doc.save(ignore_permissions=True)
		return {"error": _("Unable to connect call."), "call": public(doc)}
	doc.agent = frappe.session.user
	doc.status = "Connected"
	doc.queue_since = None
	doc.accepted_at = doc.accepted_at or now_datetime()
	doc.agent_seen_at = now_datetime()
	doc.first_agent_at = doc.first_agent_at or doc.agent_seen_at
	doc.save(ignore_permissions=True)
	user_row = frappe.db.get_value("OneChat User", {"user": frappe.session.user}, "name")
	if user_row:
		frappe.db.set_value("OneChat User", user_row, "last_voice_assigned_at", doc.agent_seen_at, update_modified=False)
	frappe.cache().delete_value("onechat:voice:answer:" + name)
	return {"sdp": agent_answer, "call": public(doc)}


@frappe.whitelist(methods=["POST"])
def command(name: str, op: str):
	guard()
	if op not in ("hold", "resume", "hangup"):
		frappe.throw(_("Unsupported call action."))
	doc = lock(name)
	require_visible(doc)
	if doc.agent != frappe.session.user:
		frappe.throw(_("Only the connected agent can control this call."), frappe.PermissionError)
	if doc.status in FINAL:
		return public(doc)
	if op == "hangup":
		try:
			send(account_for(doc), doc.call_id, "terminate")
		except SignalError:
			pass
		close_media(name)
		doc.status = "Completed"
		doc.ended_at = now_datetime()
	elif account_enabled(doc.account):
		expected = "Connected" if op == "hold" else "Held"
		if doc.status == expected:
			control(doc, op)
			doc.status = "Held" if op == "hold" else "Connected"
	doc.save(ignore_permissions=True)
	return public(doc)


@frappe.whitelist()
def ice_config():
	guard()
	if not enabled() or not any(account_enabled(name) and accounts.can_use(name) for name in (frappe.conf.get("onechat_voice_accounts") or [])):
		return []
	from onechat.calling.turn import ice_servers
	return ice_servers(frappe.conf.get("onechat_voice_browser_stun"),
		frappe.conf.get("onechat_voice_browser_turn"), frappe.conf.get("onechat_voice_turn_secret"),
		frappe.session.user)


@frappe.whitelist(methods=["POST"])
def heartbeat(name: str):
	guard()
	doc = lock(name)
	require_visible(doc)
	if doc.agent != frappe.session.user:
		frappe.throw(_("Only the connected agent can refresh this call."), frappe.PermissionError)
	if doc.status in ("Connected", "Held"):
		doc.agent_seen_at = now_datetime()
		doc.save(ignore_permissions=True)
	return public(doc)


def transfer_choices(doc):
	from onechat.calling.ivr import team_allowed
	return [row.name for row in frappe.get_all("OneChat Team", fields=["name"], order_by="name", limit_page_length=200)
		if team_allowed(doc.account, row.name)]


@frappe.whitelist()
def teams(name: str):
	guard()
	doc = frappe.get_doc(CALL, name)
	require_visible(doc)
	if doc.agent != frappe.session.user or doc.status not in ("Connected", "Held") or not account_enabled(doc.account):
		return []
	return transfer_choices(doc)


@frappe.whitelist(methods=["POST"])
def transfer(name: str, team: str):
	from onechat.calling.ivr import team_allowed
	from onechat.calling.notify import incoming

	guard()
	doc = lock(name)
	require_visible(doc)
	if doc.agent != frappe.session.user or doc.status not in ("Connected", "Held") or not account_enabled(doc.account):
		frappe.throw(_("You do not own this active call."), frappe.PermissionError)
	if not team_allowed(doc.account, team):
		frappe.throw(_("Team is unavailable."))
	# Do not weaken conversation permissions. A target team needs at least one
	# agent with access to this contact and account before a blind transfer.
	from onechat.workspace.session import can_use_app
	members = frappe.get_all("OneChat Team Member", filters={"parenttype": "OneChat Team", "parent": team}, pluck="user")
	if not any(user != frappe.session.user and can_use_app(user) and accounts.can_use(doc.account, user)
		and visibility.can_see(doc.contact, user) and can_read("OneChat Contact", doc.contact, user) for user in members):
		frappe.throw(_("No other authorized agent in this team can access the conversation."))
	control(doc, "detach_agent")
	doc.agent = None
	doc.agent_seen_at = None
	doc.queue_team = team
	doc.queue_since = now_datetime()
	doc.status = "Queued"
	doc.save(ignore_permissions=True)
	incoming(doc)
	return public(doc)
