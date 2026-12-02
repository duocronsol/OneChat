"""Explicit staging IVR adapter. One bounded long-queue job per accepted call."""
import json
import time

import frappe
from frappe.utils import now_datetime
from onechat.calling.ledger import CALL, ACCOUNT, account_enabled, lock, control, terminate_media
from onechat.calling.publish import parse_graph, validate_publish
from onechat.calling.runner import run_graph
from onechat.calling.signaling import SignalError
from onechat.inbox import accounts
from onechat.calling import reservations

FLOW = "OneChat IVR Flow"


def configured_flow(account):
	from onechat.calling.unified import native_ref
	native = frappe.conf.get("onechat_voice_unified_flows") or {}
	if isinstance(native, dict) and native.get(account):
		return native_ref(native[account])
	mapping = frappe.conf.get("onechat_voice_ivr_flows") or {}
	return mapping.get(account) if isinstance(mapping, dict) else None


def team_allowed(account, team):
	owners = accounts.teams_for(account)
	return bool(frappe.db.exists("OneChat Team", team) and (not owners or team in owners))


def snapshot(account, root):
	"""Freeze all reachable published flow definitions before accepting the call."""
	flows, pending = {}, [root]
	while pending:
		name = pending.pop()
		if name in flows:
			continue
		if not name or len(flows) >= 16:
			raise SignalError("IVR flow limit exceeded.")
		from onechat.calling.unified import PREFIX, published_graph
		if name.startswith(PREFIX):
			graph = published_graph(name[len(PREFIX):], account)
		else:
			row = frappe.db.get_value(FLOW, name, ["published_version", "published_json"], as_dict=True)
			if not row or not row.published_version or not row.published_json:
				raise SignalError("Published IVR flow unavailable.")
			graph = parse_graph(row.published_json)
			graph["published_version"] = int(row.published_version)
		validate_publish(graph, lambda team: team_allowed(account, team), lambda flow: bool(flow), user_exists=lambda _: True)
		flows[name] = graph
		pending.extend(n["config"]["flow"] for n in graph["nodes"] if n["type"] == "goto_flow")
	return flows


class Transport:
	def __init__(self, name):
		self.name = name
		self.doc = frappe.get_doc(CALL, name)
		self.steps = []
		self.chat_request = None

	def chat_available(self):
		from onechat.calling.chat_handoff import enabled_for
		return enabled_for(self.doc.account)

	def request_chat(self, message):
		self.chat_request = message

	def status(self):
		# End the read transaction before any network wait so remote hangup and
		# agent claims are visible on the next poll (MariaDB repeatable read).
		row = frappe.db.get_value(CALL, self.name, ["status", "agent", "first_agent_at"], as_dict=True)
		frappe.db.rollback()
		return row

	def alive(self):
		row = self.status()
		return bool(row and row.status in ("IVR", "Queued", "Connected", "Held") and account_enabled(self.doc.account))

	def play(self, prompt):
		deadline = time.monotonic() + 10
		while time.monotonic() < deadline:
			if not self.alive():
				raise SignalError("Call ended.")
			state = control(self.doc, "status").get("caller")
			if state == "connected":
				control(self.doc, "play", prompt=prompt)
				return
			if state in ("failed", "closed", "absent"):
				break
			time.sleep(0.25)
		raise SignalError("Caller media did not connect.")

	def playback(self):
		return control(self.doc, "status").get("playback")

	def stop(self):
		control(self.doc, "stop_prompt")

	def digits(self):
		return control(self.doc, "digits").get("digits", "")

	def trace(self, kind):
		self.steps.append(kind)

	def queue(self, team, seconds):
		doc = lock(self.name)
		if not doc or doc.status != "IVR" or not team_allowed(doc.account, team):
			frappe.db.rollback()
			raise SignalError("Team is unavailable.")
		doc.status = "Queued"
		doc.queue_team = team
		doc.queue_user = None
		doc.queue_since = now_datetime()
		reservations.set_deadline(doc, seconds, now=doc.queue_since, source="IVR")
		doc.save(ignore_permissions=True)
		from onechat.calling.notify import incoming
		incoming(doc)
		frappe.db.commit()

	def queue_user(self, user, seconds):
		from onechat.calling.direct_agent import eligible
		doc = lock(self.name)
		if not doc or doc.status != "IVR" or not eligible(doc, user):
			frappe.db.rollback()
			return False
		doc.status = "Queued"
		doc.queue_team = None
		doc.queue_user = user
		doc.queue_since = now_datetime()
		reservations.set_deadline(doc, seconds, now=doc.queue_since, source="IVR")
		doc.save(ignore_permissions=True)
		from onechat.calling.notify import incoming
		incoming(doc)
		frappe.db.commit()
		return True

	def claimed(self):
		row = self.status()
		return True if row and row.first_agent_at else None

	def unqueue(self):
		doc = lock(self.name)
		if not doc or doc.status != "Queued" or doc.first_agent_at:
			frappe.db.rollback()
			return False
		doc.status = "IVR"
		doc.queue_team = None
		doc.queue_user = None
		doc.queue_since = None
		reservations.clear_waiting(doc)
		doc.save(ignore_permissions=True)
		frappe.db.commit()
		return True


def run(name):
	transport = Transport(name)
	from onechat.calling.unified import native_ref
	native = getattr(transport.doc, "unified_flow", None)
	root = native_ref(native) if native else transport.doc.ivr_flow
	try:
		flows = json.loads(frappe.cache().get_value("onechat:voice:flows:" + name) or "{}")
		frappe.db.rollback()
		result = run_graph(flows[root], transport, flows.get)
	except Exception:
		# Avoid Frappe Error Log capture of prompt/input or provider response.
		result = "failed"
	finally:
		frappe.cache().delete_value("onechat:voice:flows:" + name)
	doc = lock(name)
	if not doc:
		frappe.db.rollback()
		return
	doc.ivr_trace = json.dumps(transport.steps)[:4000]
	if doc.status in ("IVR", "Queued") and not doc.first_agent_at:
		from onechat.calling.chat_handoff import stage
		pending = result == "chat_requested" and stage(doc, transport.chat_request)
		doc.status = "Completed" if result in ("ended", "chat_requested") else "Failed"
		doc.ended_at = now_datetime()
		reservations.clear_waiting(doc)
		doc.save(ignore_permissions=True)
		if pending:
			frappe.enqueue("onechat.calling.chat_handoff.run", name=name, enqueue_after_commit=True, queue="short", timeout=120)
		frappe.db.commit()
		if not pending:
			terminate_media(name)
	elif doc.status in ("Connected", "Held"):
		# Do not interfere with an already claimed conversation.
		doc.save(ignore_permissions=True)
		frappe.db.commit()
	else:
		doc.save(ignore_permissions=True)
		frappe.db.commit()
