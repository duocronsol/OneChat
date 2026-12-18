"""Bounded IVR transport runner, independent of Frappe.

Transport methods have bounded deadlines. Numeric gather values are discarded:
until a verified callback registry exists, only completion is exposed.
"""
import time
from datetime import datetime, timezone

from onechat.calling.runtime import Interpreter
from onechat.calling.graph import DIGITS


class CallStopped(Exception):
	pass


def run_graph(graph, transport, resolve_flow=None, *, clock=time.monotonic, sleep=time.sleep, budget=150):
	deadline = clock() + budget
	engine = Interpreter(graph, lambda: datetime.now(timezone.utc), resolve_flow, lambda kind, node: transport.trace(kind))

	def alive():
		if clock() >= deadline or not transport.alive():
			raise CallStopped()

	def wait(seconds, poll):
		until = min(deadline, clock() + seconds)
		while clock() < until:
			alive()
			value = poll()
			if value is not None:
				return value
			sleep(min(0.25, max(0, until - clock())))
		alive()
		return None

	def prompt(text):
		if not text:
			return
		alive()
		transport.play(text)
		try:
			def result():
				state = transport.playback()
				if state == "failed":
					raise CallStopped()
				return True if state == "done" else None
			if not wait(45, result):
				raise CallStopped()
		except Exception:
			# Keep the original failure when cleanup also fails.
			stage = getattr(transport, "failure_stage", None)
			try:
				transport.stop()
			except Exception:
				if stage is not None:
					transport.failure_stage = stage
			raise
		else:
			transport.stop()
		finished = getattr(transport, "prompt_finished", None)
		if finished:
			finished()

	while True:
		alive()
		effect = engine.next_effect()
		if not effect:
			return "ended"
		kind, cfg = effect["type"], effect["config"]
		# Trace node type only, never keypad digits, prompts, or customer data.
		transport.trace(kind)
		from onechat.calling.voice_issue import ACTIONS, SELECTOR, REFERENCE_DIGITS
		if kind in ACTIONS or kind == SELECTOR:
			outcome = "error"
			needs_input = kind == SELECTOR or (kind in ("issue_select", "issue_link") and cfg.get("mode", "reference") == "reference")
			if not needs_input:
				if transport.issue_action(kind, cfg):
					outcome = "default"
			else:
				for _ in range(cfg.get("retries", 1) + 1):
					alive()
					transport.digits()
					prompt(cfg["prompt"])
					collected = ""
					def issue_input():
						nonlocal collected
						for digit in transport.digits():
							if digit not in "0123456789":
								return False
							collected += digit
						if kind == SELECTOR:
							return collected if collected else None
						if len(collected) > REFERENCE_DIGITS:
							return False
						return collected if len(collected) == REFERENCE_DIGITS else None
					value = wait(cfg.get("timeout", 10 if kind == SELECTOR else 20), issue_input)
					collected = ""
					if kind == SELECTOR:
						if value in ("1", "2"):
							outcome = "existing" if value == "1" else "new"
							break
					elif value and transport.issue_action(kind, cfg, value):
						value = None
						outcome = "default"
						break
					value = None
			engine.advance(outcome)
			continue
		if kind in ("continue_chat", "continue_flow"):
			from onechat.calling.chat_handoff import PROMPT, validate
			message = validate(cfg) if kind == "continue_chat" else None
			if not (transport.chat_available() if kind == "continue_chat" else transport.flow_available(cfg)):
				return "ended"
			transport.digits()
			prompt(PROMPT)
			def consent():
				for digit in transport.digits():
					if digit in DIGITS:
						return digit == "1"
				return None
			choice = wait(15, consent)
			if choice is True:
				alive()
				if kind == "continue_chat":
					transport.request_chat(message)
				else:
					transport.request_flow(cfg)
				return "chat_requested"
			return "ended"
		if kind == "hangup":
			prompt(cfg.get("prompt"))
			return "ended"
		if kind == "greeting":
			prompt(cfg["prompt"])
			engine.advance()
			continue
		if kind in ("menu", "gather"):
			outcome = "max_retries"
			for _ in range(cfg.get("retries", 2) + 1):
				alive()
				transport.digits()  # clear stale input from previous steps
				prompt(cfg["prompt"])
				collected = ""
				def input_ready():
					nonlocal collected
					for digit in transport.digits():
						if digit not in DIGITS:
							continue
						if kind == "menu":
							return "digit:" + digit
						collected = (collected + digit)[:cfg.get("digits", 4)]
						if len(collected) >= cfg.get("digits", 4):
							return "default"
					return None
				value = wait(cfg.get("timeout", 10), input_ready)
				collected = ""
				if value and (kind == "gather" or (engine.current, value) in engine.edges or
						(engine.current, "default") in engine.edges):
					outcome = value
					break
			engine.advance(outcome)
			continue
		if kind == "dial_extension":
			queued=False
			started=None
			for _ in range(cfg.get("retries",1)+1):
				alive()
				transport.digits()
				prompt(cfg["prompt"])
				collected=""
				def extension_ready():
					nonlocal collected
					for digit in transport.digits():
						if digit not in "0123456789":
							return False
						collected+=digit
						if len(collected)>4:
							return False
					return collected if len(collected)==4 else None
				value=wait(cfg.get("timeout",10),extension_ready)
				collected=""
				if not value:
					continue
				started=clock()
				seconds=min(cfg.get("queue_timeout",30),max(0,deadline-started))
				if seconds<=0:
					raise CallStopped()
				queued=transport.queue_extension(value,seconds)
				value=None
				if queued:
					break
			if not queued:
				engine.advance("max_retries")
				continue
			result=wait(max(0,started+seconds-clock()),transport.claimed)
			if result or not transport.unqueue():
				return "handed_off"
			engine.advance("no_answer")
			continue
		if kind in ("transfer", "transfer_user"):
			# Claim is the handoff boundary: the agent owns the call from here.
			# If nobody claims, follow the published no-answer edge.
			started = clock()
			seconds = min(cfg.get("timeout", 30), max(0, deadline - started))
			if kind == "transfer_user":
				if not (transport.queue_user(cfg["user"], seconds, assign_on_connect=True) if cfg.get("assign_on_connect") == "assign_unowned" else transport.queue_user(cfg["user"], seconds)):
					engine.advance("no_answer")
					continue
			else:
				if (transport.queue(cfg["team"], seconds, assign_on_connect=True) if cfg.get("assign_on_connect") == "assign_unowned" else transport.queue(cfg["team"], seconds)) is False:
					engine.advance("no_answer")
					continue
			result = wait(max(0, started + seconds - clock()), transport.claimed)
			if result or not transport.unqueue():
				return "handed_off"
			engine.advance("no_answer")
			continue
		# HTTP callbacks are deliberately not enabled.
		raise CallStopped()
