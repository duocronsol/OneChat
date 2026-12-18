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
from onechat.calling import reservations, frozen

FLOW = "OneChat IVR Flow"
IVR_FAILURES = {"ivr_snapshot", "ivr_media_connection", "ivr_play_request", "ivr_playback", "ivr_media_control", "ivr_runtime"}


def select_incoming(account, rows):
	"""Resolve the same native trigger/account scope as chat, with exclusive call ownership.

	Account-specific triggers outrank unscoped triggers. A linked-only flow
	is never an automatic entry. Equal-priority matches are configuration
	errors, not an arbitrary winner. The archived graph is validated by
	snapshot before any provider acceptance.
	"""
	from onechat.calling.unified import TRIGGER, kind, config, native_ref
	matches = {0: [], 1: []}
	for row in rows:
		try:
			graph = json.loads(row.graph_json or "{}")
			triggers = [n for n in graph["nodes"] if kind(n) == TRIGGER]
			if len(triggers) != 1:
				raise ValueError("Invalid trigger")
			cfg = config(triggers[0])
			scope = cfg.get("account")
			mode = cfg.get("entry_mode", "incoming")
			if mode not in ("incoming", "linked"):
				raise ValueError("Invalid entry mode")
		except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
			raise SignalError("Invalid active published call trigger.") from None
		if mode == "linked" or (scope and scope != account):
			continue
		matches[int(bool(scope))].append(row.name)
	for candidates in (matches[1], matches[0]):
		if len(candidates) > 1:
			raise SignalError("Multiple incoming call triggers match at the same priority. Scope the triggers or mark linked-only flows.")
		if candidates:
			return native_ref(candidates[0])
	return None


def configured_flow(account):
	# The old account.voice_flow field is historical; it cannot control routing.
	from onechat.calling.unified import FLOW, TRIGGER_TYPE
	rows = frappe.get_all(FLOW, filters={"is_active": 1, "trigger_type": TRIGGER_TYPE,
		"published_version": [">", 0]}, fields=["name", "graph_json"], limit_page_length=201)
	if len(rows) > 200:
		raise SignalError("Too many active voice flows to resolve safely.")
	return select_incoming(account, rows)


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
		if not name.startswith(PREFIX):
			raise SignalError("Legacy IVR routing is retired; import and publish a native flow.")
		graph = published_graph(name[len(PREFIX):], account)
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
		self.flow_request = None
		self.failure_stage = "ivr_runtime"
		self.caller_ice_state = None
		self.caller_peer_state = None
		self.first_prompt_recorded = False

	def media_status(self):
		state = control(self.doc, "status")
		ice = state.get("caller_ice")
		peer = state.get("caller")
		if ice in ("new", "checking", "connected", "completed", "disconnected", "failed", "closed", "absent"):
			self.caller_ice_state = ice
		if peer in ("new", "connecting", "connected", "disconnected", "failed", "closed", "absent"):
			self.caller_peer_state = peer
		return state

	def chat_available(self):
		from onechat.calling.chat_handoff import enabled_for
		return bool(self.doc.contact and enabled_for(self.doc.account))

	def request_chat(self, message):
		self.chat_request = message

	def issue_action(self, kind, config, digits=None):
		from onechat.calling.voice_issue import apply
		return apply(self.name, kind, config, digits)

	def flow_available(self, cfg):
		from onechat.calling.chat_handoff import flow_available
		return flow_available(self.name, cfg)

	def request_flow(self, cfg):
		self.flow_request = dict(cfg)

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
		self.failure_stage = "ivr_media_connection"
		# Remote ICE/DTLS may need time after provider acceptance.
		deadline = time.monotonic() + 20
		while time.monotonic() < deadline:
			if not self.alive():
				raise SignalError("Call ended.")
			state = self.media_status().get("caller")
			if state == "connected":
				self.failure_stage = "ivr_play_request"
				control(self.doc, "play", prompt=prompt)
				self.failure_stage = "ivr_playback"
				return
			if state in ("failed", "closed", "absent"):
				break
			time.sleep(0.25)
		raise SignalError("Caller media did not connect.")

	def playback(self):
		state = self.media_status()
		if state.get("caller") in ("failed", "closed", "absent"):
			self.failure_stage = "ivr_media_connection"
			return "failed"
		return state.get("playback")

	def stop(self):
		# Cleanup must not mask the original playback/connection error.
		try:
			control(self.doc, "stop_prompt")
		except SignalError:
			if self.alive():
				self.failure_stage = "ivr_media_control"
				raise

	def prompt_finished(self):
		self.failure_stage = "ivr_runtime"
		if not self.first_prompt_recorded:
			doc = lock(self.name)
			if doc and doc.status in ("IVR", "Queued"):
				doc.ivr_first_prompt_at = now_datetime()
				doc.save(ignore_permissions=True)
				frappe.db.commit()
			else:
				frappe.db.rollback()
			self.first_prompt_recorded = True

	def digits(self):
		return control(self.doc, "digits").get("digits", "")

	def trace(self, kind):
		# Trace only bounded allowlisted node types. This is an advisory
		# projection, not a media operation or an IVR checkpoint.
		from onechat.calling.graph import NODE_TYPES
		if kind not in NODE_TYPES or len(self.steps) >= 100:
			return
		self.steps.append(kind)
		try:
			doc = lock(self.name)
			if doc and doc.status == "IVR" and not doc.first_agent_at:
				# Update only the projection; never overwrite a concurrent
				# answer, transfer or provider termination.
				frappe.db.set_value(CALL, self.name, "ivr_trace",
					json.dumps(self.steps), update_modified=False)
				try:
					from onechat.calling.activity_events import invalidate
					invalidate(doc)
				except Exception:
					pass
				frappe.db.commit()
			else:
				frappe.db.rollback()
		except Exception:
			# A diagnostic write must not interrupt live audio. Final trace
			# persistence remains the fallback.
			frappe.db.rollback()

	def queue(self, team, seconds, assign_on_connect=False):
		doc = lock(self.name)
		if not doc or doc.status != "IVR" or not doc.contact or not team_allowed(doc.account, team):
			frappe.db.rollback()
			return False
		doc.status = "Queued"
		doc.queue_team = team
		doc.queue_user = None
		doc.queue_since = now_datetime()
		doc.assign_on_connect = int(assign_on_connect is True)
		doc.assignment_outcome = None
		reservations.set_deadline(doc, seconds, now=doc.queue_since, source="IVR")
		doc.save(ignore_permissions=True)
		from onechat.calling.notify import incoming
		incoming(doc)
		frappe.db.commit()
		return True

	def queue_user(self, user, seconds, assign_on_connect=False):
		from onechat.calling.direct_agent import eligible
		doc = lock(self.name)
		if not doc or doc.status != "IVR" or not eligible(doc, user):
			frappe.db.rollback()
			return False
		doc.status = "Queued"
		doc.queue_team = None
		doc.queue_user = user
		doc.queue_since = now_datetime()
		doc.assign_on_connect = int(assign_on_connect is True)
		doc.assignment_outcome = None
		reservations.set_deadline(doc, seconds, now=doc.queue_since, source="IVR")
		doc.save(ignore_permissions=True)
		from onechat.calling.notify import incoming
		incoming(doc)
		frappe.db.commit()
		return True

	def queue_extension(self, extension, seconds):
		from onechat.calling.extensions import external_target
		# Resolve under the same durable call lock; extension row lock keeps
		# reallocation and opt-out from racing the admission decision.
		doc=lock(self.name)
		if not doc or doc.status!="IVR" or not doc.contact:
			frappe.db.rollback()
			return False
		user=external_target(extension)
		if not user:
			frappe.db.rollback()
			return False
		return self.queue_user(user,seconds)

	def claimed(self):
		row = self.status()
		return True if row and row.first_agent_at else None

	def unqueue(self):
		from onechat.calling.mobile_admission import owns_parent
		until=time.monotonic()+5
		while True:
			doc=lock(self.name)
			if not doc or doc.status!="Queued" or doc.first_agent_at:
				frappe.db.rollback()
				return False
			if not owns_parent(self.name,locking=True):
				break
			# Release the call row before waking the agent-lock-first worker.
			frappe.db.rollback()
			if time.monotonic()>=until:return False
			from onechat.calling.mobile_runtime import wake
			wake(self.name)
			time.sleep(.25)
		doc.status = "IVR"
		doc.assign_on_connect = 0
		doc.queue_team = None
		doc.queue_user = None
		doc.queue_since = None
		reservations.clear_waiting(doc)
		doc.save(ignore_permissions=True)
		frappe.db.commit()
		return True


def run(name):
	# Claim under the same durable row lock as hangup and agent transitions.
	# Duplicate workers must not delete or run another worker's snapshot.
	doc = lock(name)
	value = frozen.claim(doc)
	if value is None:
		frappe.db.rollback()
		return
	frappe.db.commit()
	transport = Transport(name)
	from onechat.calling.unified import native_ref
	try:
		transport.failure_stage = "ivr_snapshot"
		native = getattr(transport.doc, "unified_flow", None)
		root = native_ref(native) if native else None
		flows = frozen.unpack(value, root, transport.doc.ivr_revision)
		frappe.db.rollback()
		graph = flows[root]
		transport.failure_stage = "ivr_runtime"
		result = run_graph(graph, transport, flows.get)
	except Exception:
		# Avoid Frappe Error Log capture of prompt/input or provider response.
		result = "failed"
	doc = lock(name)
	if not doc:
		frappe.db.rollback()
		return
	doc.ivr_trace = json.dumps(transport.steps)[:4000]
	if transport.caller_ice_state:
		doc.caller_ice_state = transport.caller_ice_state
	if transport.caller_peer_state:
		doc.caller_peer_state = transport.caller_peer_state
	if doc.status in ("IVR", "Queued") and not doc.first_agent_at:
		from onechat.calling.chat_handoff import stage
		if result == "chat_requested" and transport.flow_request:
			from onechat.calling.chat_handoff import stage_flow
			pending = stage_flow(doc, transport.flow_request)
		else:
			pending = result == "chat_requested" and stage(doc, transport.chat_request)
		doc.status = "Completed" if result in ("ended", "chat_requested") else "Failed"
		if doc.status == "Failed":
			doc.failure_stage = transport.failure_stage if transport.failure_stage in IVR_FAILURES else "ivr_runtime"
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
