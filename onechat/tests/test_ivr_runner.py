from unittest import TestCase
from onechat.calling.runner import run_graph, CallStopped


class Fake:
	def __init__(self, digits="", claim=True):
		self.now = 0
		self.input = digits
		self.claim = claim
		self.events = []
		self.playing = False
		self.count = 0
	def clock(self): return self.now
	def sleep(self, duration): self.now += duration
	def alive(self): return True
	def play(self, text): self.playing = True; self.events.append(("play", text))
	def playback(self): return "done"
	def stop(self): self.playing = False
	def digits(self):
		self.count += 1
		return self.input if self.count == 2 else ""
	def trace(self, kind): self.events.append(("trace", kind))
	def queue(self, team, seconds): self.events.append(("queue", team))
	def claimed(self): return True if self.claim else None
	def unqueue(self): self.events.append(("unqueue",)); return True


def graph():
	return {"version":2,"entry_node":"menu","nodes":[
		{"id":"menu","type":"menu","config":{"prompt":"Press one","retries":0,"timeout":1}},
		{"id":"team","type":"transfer","config":{"team":"Support","timeout":2}},
		{"id":"end","type":"hangup","config":{"prompt":"Goodbye"}},
	],"edges":[{"from":"menu","to":"team","condition":"digit:1"},
		{"from":"menu","to":"end","condition":"max_retries"},
		{"from":"team","to":"end","condition":"no_answer"}]}


class TestIVRRunner(TestCase):
	def run_fake(self, fake, **kwargs):
		return run_graph(graph(), fake, clock=fake.clock, sleep=fake.sleep, **kwargs)
	def test_menu_routes_to_team(self):
		fake = Fake("1")
		self.assertEqual(self.run_fake(fake), "handed_off")
		self.assertIn(("queue","Support"), fake.events)
		self.assertNotIn(("trace","digit:1"), fake.events)
	def test_wrong_key_exhausts_retries(self):
		fake = Fake("9")
		self.assertEqual(self.run_fake(fake), "ended")
		self.assertNotIn(("queue","Support"), fake.events)
	def test_no_answer_follows_fallback(self):
		fake = Fake("1", claim=False)
		self.assertEqual(self.run_fake(fake), "ended")
		self.assertIn(("unqueue",), fake.events)
		self.assertIn(("play","Goodbye"), fake.events)
	def test_budget(self):
		with self.assertRaises(CallStopped):
			self.run_fake(Fake(), budget=0)
	def test_failed_playback_stops(self):
		fake = Fake()
		fake.playback = lambda: "failed"
		with self.assertRaises(CallStopped):
			self.run_fake(fake)
		self.assertFalse(fake.playing)

	def test_unavailable_team_follows_no_answer_without_waiting(self):
		fake = Fake("1")
		fake.queue = lambda team, seconds: False
		self.assertEqual(self.run_fake(fake), "ended")
		self.assertIn(("play","Goodbye"), fake.events)
		self.assertNotIn(("unqueue",), fake.events)

	def test_cleanup_error_does_not_mask_primary_playback_failure(self):
		fake = Fake()
		fake.failure_stage = "ivr_playback"
		fake.playback = lambda: "failed"
		def stop():
			fake.failure_stage = "ivr_media_control"
			raise RuntimeError("cleanup")
		fake.stop = stop
		with self.assertRaises(CallStopped):
			self.run_fake(fake)
		self.assertEqual(fake.failure_stage,"ivr_playback")
