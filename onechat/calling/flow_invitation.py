"""A narrow chat-to-voice invitation using the normal OneChat message pipeline.

An invitation is not a call reservation or session continuation. It does not
silently stop other flows, assume that the customer accepts, or dial a number.
"""
import json
import re
from onechat.calling.invite import payload, validate_message, enabled_for
from onechat.calling.graph import GraphError

KIND = "invite_customer_call"
TRIGGERS = {"message_received", "whatsapp_trigger", "whatsapp_incoming_trigger", "button_clicked",
	"form_submitted", "order_placed", "chat_link_opened"}


def validate_config(config):
	if not isinstance(config, dict) or set(config) - {"text", "button", "ttl_minutes", "voice_flow", "agent"}:
		raise GraphError("Invalid call invitation settings.")
	from onechat.calling.graph import identifier
	if config.get("agent") and (not identifier(config["agent"]) or config.get("voice_flow")):
		raise GraphError("Choose either a direct agent or a voice flow.")
	if config.get("voice_flow") and not identifier(config["voice_flow"]):
		raise GraphError("Invalid destination voice flow.")
	text = config.get("text")
	if not isinstance(text, str) or "{{" in text or "}}" in text:
		raise GraphError("Use literal invitation text.")
	spec = {"type": "voice_call", "button": config.get("button") or "Call now",
		"ttl_minutes": config.get("ttl_minutes", 15)}
	try:
		payload(text, spec)
	except ValueError as exc:
		raise GraphError(str(exc)) from exc
	return text, spec


def validate_graph_invites(graph):
	rows = [node for node in graph.nodes.values() if graph.kind(node) == KIND]
	if not rows:
		return
	trigger = graph.trigger()
	kind = graph.kind(graph.nodes[trigger]) if trigger else None
	config = graph.config(graph.nodes[trigger]) if trigger else {}
	if kind not in TRIGGERS or (config.get("channel") or "WhatsApp") != "WhatsApp":
		raise GraphError("Call invitations need a WhatsApp customer-message trigger.")
	for node in rows:
		cfg = graph.config(node)
		validate_config(cfg)
		if cfg.get("voice_flow"):
			import frappe
			if not frappe.db.get_value("OneChat Flow", {"name":cfg["voice_flow"],"is_active":1,"trigger_type":"WhatsApp Call"},"published_version"):
				raise GraphError("Choose an active published voice destination.")


def session_issue(run):
    name = getattr(getattr(run, "session", None), "issue_conversation", None)
    return name if isinstance(name, str) and name else None


def scoped_issue(name, contact, account, user):
    import frappe
    from onechat.inbox import issue_store as store
    from onechat.workspace.session import can_read
    if not name:
        return None
    store.lock_contact(contact, account)
    row = frappe.db.get_value(store.ISSUE, {"name": name, "contact": contact, "whatsapp_account": account,
        "issue_access_state": "Verified", "status": ["in", ["Open", "Pending"]]}, store.FIELDS,
        as_dict=True, for_update=True)
    if not row or not store.allowed(row, user) or not can_read(store.ISSUE, name, user):
        raise GraphError("The automation user cannot access this conversation.")
    return row


def validate_scoped_message(doc):
    """Only the worker's exact persisted session/correlation may send a bot CTA."""
    import frappe
    from onechat.automation import run_as
    from onechat.calling import invitation_tracking as tracking, direct_invitation, ledger
    from onechat.workspace.session import require
    user = run_as.automation_user()
    issue = getattr(doc, "issue_conversation", None)
    if (not run_as.active() or not user or user in ("Administrator", "Guest") or user != frappe.session.user
        or not doc.flags.onechat_flow or not doc.flags.onechat_issue_writer or doc.type != "Outgoing"
        or doc.source != "Bot" or doc.reference_doctype != "OneChat Conversation" or doc.reference_name != issue
        or doc.issue_route_state != "Linked" or not enabled_for(doc.whatsapp_account)
        or not tracking.enabled_for(doc.whatsapp_account)):
        raise GraphError("Conversation invitation is unavailable.")
    require("OneChat Message", "create")
    row = scoped_issue(issue, doc.whatsapp_contact, doc.whatsapp_account, user)
    if (not row or ledger.exact_contact(doc.whatsapp_account, doc.to) != row.contact
            or not direct_invitation.open_window(row.contact, row.whatsapp_account)
            or frappe.db.get_value("OneChat Contact", row.contact, "opted_out")):
        raise GraphError("Conversation invitation is unavailable.")
    token = json.loads(doc.buttons or "{}").get("payload")
    if not tracking.valid_payload(token):
        raise GraphError("Conversation invitation requires correlation.")
    record = frappe.db.get_value(tracking.DOCTYPE, {"payload_digest": tracking.digest(token),
        "account": row.whatsapp_account, "contact": row.contact, "issue_conversation": row.name,
        "requested_by": user, "status": "Preparing"}, ["name", "origin_session", "origin_node", "origin_flow"], as_dict=True)
    if (not record or not record.origin_session or not record.origin_node
        or frappe.flags.onechat_issue_flow_invite_scope != (user, row.name, record.origin_session, record.name)
        or not frappe.db.exists("OneChat Flow Session", {"name": record.origin_session,
            "contact": row.contact, "whatsapp_account": row.whatsapp_account, "issue_conversation": row.name,
            "status": ["in", ["Running", "Waiting"]]})):
        raise GraphError("Conversation invitation is unavailable.")


def create_invitation(contact, account, config, automation_user, tracked_run=None):
	"""Check the real automation identity, exact account/contact and open window.

	Unlike generic bot sends, require the explicit configured automation user,
	normal document create permission and current contact/account visibility.
	"""
	import frappe
	from onechat.inbox import contact_accounts
	from onechat.workspace.session import can_read
	text, spec = validate_config(config)
	if not automation_user or automation_user in ("Administrator", "Guest") or frappe.session.user != automation_user:
		raise GraphError("Configure a permitted, non-Administrator automation user before sending call invitations.")
	if not contact or not account or not enabled_for(account):
		raise GraphError("This conversation is not enabled for call invitations.")
	issue_name = session_issue(tracked_run[0]) if tracked_run else None
	issue = scoped_issue(issue_name, contact, account, automation_user) if issue_name else None
	row = frappe.get_doc("OneChat Contact", contact)
	if not issue and not can_read("OneChat Contact", contact, automation_user):
		raise GraphError("The automation user cannot read this conversation.")
	if (row.disable or row.channel != "WhatsApp" or row.whatsapp_account != account
		or not re.fullmatch(r"[0-9]{7,15}", row.wa_number or "")):
		raise GraphError("An exact WhatsApp conversation is required.")
	window = next((entry for entry in contact_accounts.rows_of(contact) if entry.account == account), None)
	if not window or not contact_accounts.window_open(window):
		raise GraphError("A currently open WhatsApp message window is required.")
	from onechat.calling import invitation_tracking as tracking
	record, correlation = None, None
	target = config.get("voice_flow")
	agent = config.get("agent")
	if (target or agent or issue) and (not tracked_run or not tracking.enabled_for(account)):
		raise GraphError("Enable invitation routing for this account.")
	if tracked_run and tracking.enabled_for(account):
		run, node = tracked_run
		record, correlation = tracking.begin(run, node, spec["ttl_minutes"], target=target, agent=agent) if agent else tracking.begin(run, node, spec["ttl_minutes"], target=target)
		if correlation:
			spec["payload"] = correlation
	previous = frappe.flags.get("onechat_issue_flow_invite_scope")
	try:
		doc = frappe.get_doc({"doctype": "OneChat Message", "type": "Outgoing", "message_type": "Manual",
			"source": "Bot", "content_type": "interactive", "whatsapp_account": account, "to": row.wa_number,
			"reference_doctype": "OneChat Contact", "reference_name": contact,
			"message": text, "buttons": json.dumps(spec)})
		if issue:
			if not record or not correlation:
				raise GraphError("Conversation invitation requires correlation.")
			doc.update({"whatsapp_contact": issue.contact, "issue_conversation": issue.name, "issue_route_state": "Linked",
				"reference_doctype": "OneChat Conversation", "reference_name": issue.name})
			doc.flags.onechat_issue_writer = True
			doc.flags.onechat_flow = True
			frappe.flags.onechat_issue_flow_invite_scope = (automation_user, issue.name, tracked_run[0].session.name, record.name)
			validate_message(doc)
			# Scoped message permission hooks deny generic create. The explicit
			# scoped validator above checks normal create permission and exact
			# session authority before using the internal writer.
			doc.insert(ignore_permissions=True)
		else:
			validate_message(doc)
			doc.flags.onechat_flow = True
			doc.insert()  # legacy normal document create permission
		if not doc.message_id or doc.status != "Success":
			raise GraphError("Message acceptance could not be confirmed.")
	except Exception:
		tracking.mark(record, "Failed")
		# Avoid recording provider payload, correlation or credentials in flow logs.
		raise GraphError("The call invitation could not be sent.") from None
	finally:
		frappe.flags.onechat_issue_flow_invite_scope = previous
	tracking.mark(record, "Invited", doc.name)
	return doc.name


def run_step(run, node_id, config):
	from onechat.automation.steps import Result
	text, spec = validate_config(config)
	if run.simulate:
		run.note("Call invitation: " + text + " [" + spec["button"] + "]")
		if config.get("voice_flow"):
			run.note("Selected voice destination: " + config["voice_flow"])
		return Result(handle="sent", output={"simulated": True})
	from onechat.automation.run_as import automation_user
	if not run.flow.get("is_active") or not run.flow.get("published_version"):
		raise GraphError("Publish and activate the flow before sending live call invitations.")
	account = run.session.whatsapp_account if run.session else None
	name = create_invitation(run.contact, account, config, automation_user(), tracked_run=(run,node_id))
	return Result(handle="sent", output={"message": name})
