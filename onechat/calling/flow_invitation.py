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
	row = frappe.get_doc("OneChat Contact", contact)
	if not can_read("OneChat Contact", contact, automation_user):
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
	if (target or agent) and (not tracked_run or not tracking.enabled_for(account)):
		raise GraphError("Enable invitation routing for this account.")
	if tracked_run and tracking.enabled_for(account):
		run, node = tracked_run
		record, correlation = tracking.begin(run, node, spec["ttl_minutes"], target=target, agent=agent) if agent else tracking.begin(run, node, spec["ttl_minutes"], target=target)
		if correlation:
			spec["payload"] = correlation
	try:
		doc = frappe.get_doc({"doctype": "OneChat Message", "type": "Outgoing", "message_type": "Manual",
			"source": "Bot", "content_type": "interactive", "whatsapp_account": account, "to": row.wa_number,
			"reference_doctype": "OneChat Contact", "reference_name": contact,
			"message": text, "buttons": json.dumps(spec)})
		validate_message(doc)
		doc.flags.onechat_flow = True
		doc.insert()  # intentionally not ignore_permissions=True
		if not doc.message_id or doc.status != "Success":
			raise GraphError("Message acceptance could not be confirmed.")
	except Exception:
		tracking.mark(record, "Failed")
		# Avoid recording provider payload, correlation or credentials in flow logs.
		raise GraphError("The call invitation could not be sent.") from None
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
