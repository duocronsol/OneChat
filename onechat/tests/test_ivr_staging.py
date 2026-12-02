from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch, MagicMock
import json

from onechat.calling import ivr, agent, ledger
from onechat.calling.signaling import SignalError
from onechat.tests.test_ivr_runner import graph as runner_graph


def graph():
	value = runner_graph()
	value["nodes"][1]["config"]["timeout"] = 5
	return value


class TestIVRStaging(TestCase):
	def test_snapshot_validates_team_and_freezes_version(self):
		row = SimpleNamespace(published_version=2, published_json=json.dumps(graph()))
		with patch.object(ivr.frappe.db, "get_value", return_value=row), patch.object(ivr, "team_allowed", return_value=True):
			flows = ivr.snapshot("account", "root")
			self.assertEqual(flows["root"]["entry_node"], "menu")
			row.published_json = "{}"
			self.assertEqual(flows["root"]["entry_node"], "menu")

	def test_snapshot_rejects_unavailable_team(self):
		row = SimpleNamespace(published_version=1, published_json=json.dumps(graph()))
		with patch.object(ivr.frappe.db, "get_value", return_value=row), patch.object(ivr, "team_allowed", return_value=False):
			with self.assertRaises(ValueError):
				ivr.snapshot("account", "root")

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
		with patch.object(ledger, "enabled", return_value=True), patch.object(ledger, "account_enabled", return_value=True), patch.object(ledger, "lock", return_value=doc), patch.object(ledger.frappe, "get_doc", return_value=account), patch.object(ledger, "control", return_value={"sdp":"v=0"}), patch("onechat.calling.meta.send") as send, patch.object(ivr, "configured_flow", return_value="root"), patch.object(ivr, "snapshot", return_value={"root":graph()}), patch.object(ledger.frappe, "enqueue") as enqueue, patch.object(ledger.frappe, "cache") as cache:
			cache.return_value.get_value.return_value = "v=0"
			ledger.prepare("call-name")
			self.assertEqual(doc.status, "IVR")
			self.assertEqual(doc.provider_accepted, 1)
			self.assertEqual([args.args[2] for args in send.call_args_list], ["pre_accept", "accept"])
			enqueue.assert_called_once_with("onechat.calling.ivr.run", name="call-name", enqueue_after_commit=True, queue="long", timeout=210)
			ledger.prepare("call-name")
			self.assertEqual(send.call_count, 2)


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
		with patch.object(agent, "guard"), patch.object(agent, "lock", return_value=doc), patch.object(agent, "require_visible"), patch.object(agent.frappe, "session", SimpleNamespace(user="agent")), patch.object(agent, "account_enabled", return_value=True), patch.object(ivr, "team_allowed", return_value=True), patch.object(agent.frappe, "get_all", return_value=["next-agent"]), patch("onechat.workspace.session.can_use_app", return_value=True), patch.object(agent.accounts, "can_use", return_value=True), patch.object(agent.visibility, "can_see", return_value=True), patch.object(agent, "can_read", return_value=True), patch.object(agent, "control") as control, patch("onechat.calling.notify.incoming") as incoming:
			agent.transfer("call", "Billing")
			control.assert_called_once_with(doc, "detach_agent")
			self.assertIsNone(doc.agent)
			self.assertEqual(doc.status, "Queued")
			self.assertEqual(doc.queue_team, "Billing")
			incoming.assert_called_once_with(doc)
