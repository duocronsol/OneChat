from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch, MagicMock
import json

from onechat.calling import ivr, agent, ledger, unified
from onechat.calling.signaling import SignalError
from onechat.tests.test_ivr_runner import graph as runner_graph


def graph():
	value = runner_graph()
	value["nodes"][1]["config"]["timeout"] = 5
	value["published_version"] = 1
	return value


class TestIVRStaging(TestCase):
	def setUp(self):
		# Legacy IVR fixture has no mobile race for this parent.
		guard=patch("onechat.calling.mobile_admission.owns_parent",return_value=False)
		guard.start()
		self.addCleanup(guard.stop)

	def test_snapshot_validates_team_and_freezes_version(self):
		value = graph()
		value["published_version"] = 2
		with patch.object(unified,"published_graph",return_value=value),patch.object(ivr,"team_allowed",return_value=True):
			flows=ivr.snapshot("account","native:root")
			self.assertEqual(flows["native:root"]["entry_node"],"menu")
			self.assertEqual(flows["native:root"]["published_version"],2)

	def test_snapshot_rejects_unavailable_team(self):
		with patch.object(unified,"published_graph",return_value=graph()),patch.object(ivr,"team_allowed",return_value=False):
			with self.assertRaises(ValueError):
				ivr.snapshot("account","native:root")

	def test_account_team_rule(self):
		with patch.object(ivr.accounts, "teams_for", return_value={"Billing"}), patch.object(ivr.frappe.db, "exists", return_value=True):
			self.assertTrue(ivr.team_allowed("account", "Billing"))
			self.assertFalse(ivr.team_allowed("account", "Support"))

	def test_queue_visibility_cannot_bypass_team(self):
		doc = SimpleNamespace(contact="C1", account="account", queue_team="Billing")
		with patch.object(agent.accounts, "can_use", return_value=True), patch.object(agent.visibility, "teams_of", return_value=["Support"]), patch.object(agent.visibility, "can_see") as see, patch.object(agent, "can_read", return_value=True):
			self.assertFalse(agent.visible(doc))
			see.assert_not_called()

	def test_queue_visibility_requires_contact_permission(self):
		doc = SimpleNamespace(contact="C1", account="account", queue_team="Billing")
		with patch.object(agent.accounts, "can_use", return_value=True), patch.object(agent.visibility, "teams_of", return_value=["Billing"]), patch.object(agent.visibility, "can_see", return_value=False), patch.object(agent, "can_read", return_value=True):
			self.assertFalse(agent.visible(doc))

	def test_staging_prepare_accepts_and_queues_published_flow_once(self):
		doc = MagicMock()
		doc.status = "Ringing"
		doc.prepared = 0
		doc.contact = "C1"
		doc.account = "account"
		doc.phone_id = "123"
		doc.call_id = "call"
		account = SimpleNamespace(phone_id="123")
		with patch.object(ledger, "enabled", return_value=True), patch.object(ledger, "account_enabled", return_value=True), patch.object(ledger, "lock", return_value=doc), patch.object(ledger.frappe, "get_doc", return_value=account), patch.object(ledger, "control", return_value={"sdp":"v=0"}), patch("onechat.calling.meta.send") as send, patch.object(ivr, "configured_flow", return_value="native:root"), patch.object(ivr, "snapshot", return_value={"native:root":graph()}), patch.object(ledger.frappe, "enqueue") as enqueue, patch.object(ledger.frappe, "cache") as cache:
			cache.return_value.get_value.return_value = "v=0"
			ledger.prepare("call-name")
			self.assertEqual(doc.status, "IVR")
			self.assertEqual(doc.provider_accepted, 1)
			self.assertEqual([args.args[2] for args in send.call_args_list], ["pre_accept", "accept"])
			enqueue.assert_called_once_with("onechat.calling.ivr.run", name="call-name", enqueue_after_commit=True, queue="long", timeout=210, at_front=True)
			ledger.prepare("call-name")
			self.assertEqual(send.call_count, 2)


	def test_preparation_retries_snapshot_conflict_before_provider_action(self):
		class Deadlock(Exception): pass
		class Timeout(Exception): pass
		doc=SimpleNamespace(status="Ringing",prepared=0,account="a")
		with patch.object(ledger.frappe,"QueryDeadlockError",Deadlock,create=True), patch.object(ledger.frappe,"QueryTimeoutError",Timeout,create=True), patch.object(ledger,"enabled",return_value=True), patch.object(ledger,"lock",side_effect=[Deadlock(),doc]) as lock, patch.object(ledger,"account_enabled",return_value=True), patch.object(ledger.frappe.db,"rollback") as rollback, patch.object(ledger.time,"sleep"):
			self.assertIs(ledger.preparation_lock("call"),doc)
			self.assertEqual(lock.call_count,2)
			rollback.assert_called_once_with()

	def test_retry_does_not_reopen_terminal_call(self):
		class Deadlock(Exception): pass
		class Timeout(Exception): pass
		doc=SimpleNamespace(status="Missed",prepared=0,account="a")
		with patch.object(ledger.frappe,"QueryDeadlockError",Deadlock,create=True), patch.object(ledger.frappe,"QueryTimeoutError",Timeout,create=True), patch.object(ledger,"enabled",return_value=True), patch.object(ledger,"lock",side_effect=[Deadlock(),doc]), patch.object(ledger,"account_enabled",return_value=True), patch.object(ledger.frappe.db,"rollback"), patch.object(ledger.time,"sleep"), patch.object(ledger,"control") as media, patch("onechat.calling.meta.send") as send:
			ledger.prepare("call")
			media.assert_not_called()
			send.assert_not_called()

	def test_transfer_rejects_unavailable_team_before_media_change(self):
		doc = SimpleNamespace(agent="agent", status="Connected", account="account", contact="C1")
		with patch.object(agent, "guard"), patch.object(agent, "lock", return_value=doc), patch.object(agent, "require_visible"), patch.object(agent.frappe, "session", SimpleNamespace(user="agent")), patch.object(agent, "account_enabled", return_value=True), patch.object(ivr, "team_allowed", return_value=False), patch.object(agent.frappe, "throw", side_effect=PermissionError), patch.object(agent, "control") as control:
			with self.assertRaises(PermissionError):
				agent.transfer("call", "Other")
			control.assert_not_called()

	def test_transfer_requires_other_authorized_agent(self):
		doc = SimpleNamespace(agent="agent", status="Connected", account="account", contact="C1")
		with patch.object(agent, "guard"), patch.object(agent, "lock", return_value=doc), patch.object(agent, "require_visible"), patch.object(agent.frappe, "session", SimpleNamespace(user="agent")), patch.object(agent, "account_enabled", return_value=True), patch.object(ivr, "team_allowed", return_value=True), patch.object(agent.frappe, "get_all", return_value=["agent"]), patch.object(agent.frappe, "throw", side_effect=PermissionError), patch.object(agent, "control") as control:
			with self.assertRaises(PermissionError):
				agent.transfer("call", "Other")
			control.assert_not_called()

	def test_transfer_detaches_agent_and_enqueues_new_team(self):
		doc = MagicMock()
		doc.agent, doc.status, doc.account, doc.contact = "agent", "Held", "account", "C1"
		doc.agent_device_digest = None
		with patch.object(agent, "guard"), patch.object(agent, "lock", return_value=doc), patch.object(agent, "require_visible"), patch.object(agent.frappe, "session", SimpleNamespace(user="agent")), patch.object(agent, "account_enabled", return_value=True), patch.object(ivr, "team_allowed", return_value=True), patch.object(agent.frappe, "get_all", return_value=["next-agent"]), patch("onechat.workspace.session.can_use_app", return_value=True), patch.object(agent.accounts, "can_use", return_value=True), patch.object(agent.visibility, "can_see", return_value=True), patch.object(agent, "route_destination", return_value=True), patch.object(agent, "control") as control, patch("onechat.calling.notify.incoming") as incoming:
			agent.transfer("call", "Billing")
			control.assert_called_once_with(doc, "detach_agent")
			self.assertIsNone(doc.agent)
			self.assertEqual(doc.status, "Queued")
			self.assertEqual(doc.queue_team, "Billing")
			incoming.assert_called_once_with(doc)

	def test_anonymous_transport_never_queues_or_requests_chat(self):
		doc=SimpleNamespace(status="IVR",contact=None,account="a")
		with patch.object(ivr.frappe,"get_doc",return_value=doc),patch.object(ivr,"lock",return_value=doc),patch.object(ivr,"team_allowed") as team,patch("onechat.calling.chat_handoff.enabled_for",return_value=True) as chat:
			t=ivr.Transport("call")
			self.assertFalse(t.queue("Support",10))
			team.assert_not_called()
			self.assertFalse(t.chat_available())
			chat.assert_not_called()

	def test_anonymous_call_can_prepare_public_flow(self):
		doc=MagicMock()
		doc.status,doc.prepared,doc.contact,doc.account,doc.phone_id,doc.call_id="Ringing",0,None,"a","123","call"
		with patch.object(ledger,"enabled",return_value=True),patch.object(ledger,"account_enabled",return_value=True),patch.object(ledger,"lock",return_value=doc),patch.object(ledger.frappe,"get_doc",return_value=SimpleNamespace(phone_id="123")),patch.object(ledger,"control",return_value={"sdp":"v=0"}),patch("onechat.calling.meta.send") as send,patch("onechat.calling.invitation_route.resolve",return_value=None),patch.object(ivr,"configured_flow",return_value="native:root"),patch.object(ivr,"snapshot",return_value={"native:root":graph()}),patch.object(ledger.frappe,"enqueue"),patch.object(ledger.frappe,"cache") as cache:
			cache.return_value.get_value.return_value="v=0"
			ledger.prepare("call")
			self.assertEqual(doc.status,"IVR")
			self.assertEqual(doc.prepared,1)
			self.assertIsNone(doc.failure_stage)
			self.assertEqual(send.call_count,2)

	def test_bad_route_never_negotiates_media(self):
		doc=MagicMock()
		doc.status,doc.prepared,doc.contact,doc.account,doc.phone_id="Ringing",0,None,"a","123"
		with patch.object(ledger,"enabled",return_value=True),patch.object(ledger,"account_enabled",return_value=True),patch.object(ledger,"lock",return_value=doc),patch.object(ledger.frappe,"get_doc",return_value=SimpleNamespace(phone_id="123")),patch.object(ledger,"control") as media,patch("onechat.calling.invitation_route.resolve",return_value=None),patch.object(ivr,"configured_flow",return_value=None),patch.object(ledger,"terminate_media"),patch.object(ledger.frappe,"cache") as cache:
			cache.return_value.get_value.return_value="v=0"
			ledger.prepare("call")
			media.assert_not_called()
			self.assertEqual(doc.failure_stage,"routing")
			self.assertEqual(doc.status,"Failed")

	def test_media_connection_failure_is_distinguished(self):
		doc=SimpleNamespace()
		with patch.object(ivr.frappe,"get_doc",return_value=doc),patch.object(ivr.Transport,"alive",return_value=True),patch.object(ivr,"control",return_value={"caller":"failed"}):
			t=ivr.Transport("call")
			with self.assertRaises(SignalError):
				t.play("Welcome")
			self.assertEqual(t.failure_stage,"ivr_media_connection")

	def test_playback_rejection_is_distinguished(self):
		doc=SimpleNamespace()
		with patch.object(ivr.frappe,"get_doc",return_value=doc),patch.object(ivr.Transport,"alive",return_value=True),patch.object(ivr,"control",side_effect=[{"caller":"connected"},SignalError("private")]):
			t=ivr.Transport("call")
			with self.assertRaises(SignalError):
				t.play("Welcome")
			self.assertEqual(t.failure_stage,"ivr_play_request")

	def test_remote_disconnect_during_playback_is_distinguished(self):
		with patch.object(ivr.frappe,"get_doc"),patch.object(ivr,"control",return_value={"caller":"closed","playback":"playing"}):
			t=ivr.Transport("call")
			self.assertEqual(t.playback(),"failed")
			self.assertEqual(t.failure_stage,"ivr_media_connection")

	def test_frozen_graph_survives_cache_loss_and_rejects_wrong_revision(self):
		from onechat.calling import frozen
		flows={"native:root":graph()}
		value=frozen.pack("native:root",flows)
		flows["native:root"]["published_version"]=2
		self.assertEqual(frozen.unpack(value,"native:root",1)["native:root"]["published_version"],1)
		with self.assertRaises(SignalError):
			frozen.unpack(value,"native:root",2)
		with self.assertRaises(SignalError):
			frozen.unpack(value,"native:other",1)

	def test_worker_claim_is_one_time_and_consumes_snapshot(self):
		from onechat.calling import frozen
		doc=MagicMock()
		doc.status,doc.first_agent_at,doc.ivr_started_at,doc.ivr_frozen_graph="IVR",None,None,"snapshot"
		self.assertEqual(frozen.claim(doc),"snapshot")
		self.assertIsNone(doc.ivr_frozen_graph)
		self.assertIsNone(frozen.claim(doc))
		doc.save.assert_called_once_with(ignore_permissions=True)

	def test_terminal_or_duplicate_worker_does_not_execute_or_terminate(self):
		doc=MagicMock()
		doc.status,doc.first_agent_at,doc.ivr_started_at="IVR",None,"already-claimed"
		with patch.object(ivr,"lock",return_value=doc),patch.object(ivr,"Transport") as t,patch.object(ivr,"terminate_media") as terminate:
			ivr.run("call")
			t.assert_not_called()
			terminate.assert_not_called()

	def test_frozen_missing_or_malformed_graph_fails_closed(self):
		from onechat.calling import frozen
		for value in ("","{}", "[]", "not json"):
			with self.assertRaises(SignalError):
				frozen.unpack(value,"native:root",1)

	def test_media_status_keeps_only_fixed_state_labels(self):
		with patch.object(ivr.frappe,"get_doc"),patch.object(ivr,"control",side_effect=[{"caller":"connecting","caller_ice":"checking"},{"caller":"private","caller_ice":"private"}]):
			t=ivr.Transport("call")
			t.media_status()
			t.media_status()
			self.assertEqual(t.caller_ice_state,"checking")
			self.assertEqual(t.caller_peer_state,"connecting")

	def test_first_prompt_completion_recorded_once(self):
		doc=MagicMock()
		doc.status="IVR"
		with patch.object(ivr.frappe,"get_doc"),patch.object(ivr,"lock",return_value=doc) as claim:
			t=ivr.Transport("call")
			t.prompt_finished()
			t.prompt_finished()
			claim.assert_called_once_with("call")
			doc.save.assert_called_once_with(ignore_permissions=True)

	def test_live_trace_persists_only_safe_types(self):
		doc=MagicMock()
		doc.status,doc.first_agent_at="IVR",None
		with patch.object(ivr.frappe,"get_doc",return_value=doc),patch.object(ivr,"lock",return_value=doc),patch.object(ivr.frappe.db,"set_value") as write,patch.object(ivr.frappe.db,"commit") as commit:
			t=ivr.Transport("call")
			t.trace("greeting")
			t.trace("private input")
			t.trace("menu")
			self.assertEqual(t.steps,["greeting","menu"])
			self.assertEqual(write.call_args.args[2:4],("ivr_trace",'["greeting", "menu"]'))
			self.assertEqual(commit.call_count,2)

	def test_trace_does_not_mutate_answered_or_terminal_calls(self):
		doc=MagicMock()
		doc.status,doc.first_agent_at="Connected",True
		with patch.object(ivr.frappe,"get_doc",return_value=doc),patch.object(ivr,"lock",return_value=doc),patch.object(ivr.frappe.db,"set_value") as write,patch.object(ivr.frappe.db,"rollback") as rollback:
			t=ivr.Transport("call")
			t.trace("menu")
			write.assert_not_called()
			rollback.assert_called_once()

	def test_trace_failure_does_not_interrupt_flow(self):
		with patch.object(ivr.frappe,"get_doc"),patch.object(ivr,"lock",side_effect=RuntimeError("private")),patch.object(ivr.frappe.db,"rollback") as rollback:
			t=ivr.Transport("call")
			t.trace("greeting")
			self.assertEqual(t.steps,["greeting"])
			rollback.assert_called_once()

	def test_trace_is_bounded(self):
		with patch.object(ivr.frappe,"get_doc"),patch.object(ivr,"lock",return_value=None):
			t=ivr.Transport("call")
			t.steps=["menu"]*100
			t.trace("greeting")
			self.assertEqual(len(t.steps),100)
