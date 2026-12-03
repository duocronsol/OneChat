from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch, MagicMock

from onechat.calling import ledger, agent
from onechat.calling.signaling import CallEvent


class TestVoiceLedger(TestCase):
	def test_explicit_account_setting(self):
		with patch.object(ledger.frappe,"conf",{}),patch.object(ledger.frappe.db,"has_column",return_value=True),patch.object(ledger.frappe.db,"exists",side_effect=lambda dt,filters:filters["name"]=="a"):
			self.assertTrue(ledger.account_enabled("a"))
			self.assertFalse(ledger.account_enabled("b"))
		with patch.object(ledger.frappe,"conf",{"onechat_voice_emergency_stop":1}):
			self.assertFalse(ledger.account_enabled("a"))

	def test_exact_contact_does_not_guess(self):
		with patch.object(ledger.frappe, "get_all", return_value=["contact"]) as query:
			self.assertIsNone(ledger.exact_contact("a", "BSUID.123"))
			query.assert_not_called()
			self.assertEqual(ledger.exact_contact("a", "17122207512"), "contact")
			self.assertEqual(query.call_args.kwargs["filters"]["wa_number"], "17122207512")
			self.assertEqual(query.call_args.kwargs["filters"]["whatsapp_account"], "a")
		with patch.object(ledger.frappe, "get_all", return_value=["one", "two"]):
			self.assertIsNone(ledger.exact_contact("a", "17122207512"))

	def test_wrong_waba_or_signature_does_not_record(self):
		value = {"metadata": {"phone_number_id": "123"}}
		account = MagicMock()
		account.name = "a"
		with patch.object(ledger, "enabled", return_value=True), patch.object(ledger, "account_enabled", return_value=True), patch.object(ledger.frappe, "get_all", return_value=["a"]) as query, patch.object(ledger.frappe, "get_doc", return_value=account), patch.object(ledger, "verify_account_signature", return_value=False), patch.object(ledger, "record") as record:
			ledger.accept_change(value, "waba", b"{}", "sha256=invalid")
			record.assert_not_called()
			self.assertEqual(query.call_args.kwargs["filters"]["business_id"], "waba")
			self.assertEqual(query.call_args.kwargs["filters"]["phone_id"], "123")

	def test_terminal_not_reopened(self):
		doc = SimpleNamespace(status="Completed", peer="17122207512")
		event = CallEvent("123", "call", "connect", "USER_INITIATED", doc.peer, "1", "v=0", "offer")
		with patch.object(ledger, "lock", return_value=doc), patch.object(ledger.frappe, "cache") as cache:
			ledger.record("a", event)
			cache.assert_not_called()

	def test_duplicate_offer_not_enqueued(self):
		doc = SimpleNamespace(status="Ringing", peer="17122207512", offer_received=1)
		event = CallEvent("123", "call", "connect", "USER_INITIATED", doc.peer, "1", "v=0", "offer")
		with patch.object(ledger, "lock", return_value=doc), patch.object(ledger.frappe, "enqueue") as enqueue:
			ledger.record("a", event)
			enqueue.assert_not_called()

	def test_permission_scope_checks_account_and_contact(self):
		doc = SimpleNamespace(contact="customer", account="a")
		with patch.object(agent.accounts, "can_use", return_value=False), patch.object(agent.visibility, "can_see") as see:
			self.assertFalse(agent.visible(doc))
			see.assert_not_called()
		with patch.object(agent.accounts, "can_use", return_value=True), patch.object(agent.visibility, "can_see", return_value=True), patch.object(agent, "can_read", return_value=False):
			self.assertFalse(agent.visible(doc))
		with patch.object(agent.accounts, "can_use", return_value=True), patch.object(agent.visibility, "can_see", return_value=True), patch.object(agent, "can_read", return_value=True):
			self.assertTrue(agent.visible(doc))

	def test_unowned_call_cannot_be_controlled(self):
		doc = SimpleNamespace(agent="someone-else", status="Connected")
		with patch.object(agent, "guard"), patch.object(agent, "lock", return_value=doc), patch.object(agent, "require_visible"), patch.object(agent.frappe, "session", SimpleNamespace(user="agent")), patch.object(agent.frappe, "throw", side_effect=PermissionError), patch.object(agent, "control") as control:
			with self.assertRaises(PermissionError):
				agent.command("call", "hold")
			control.assert_not_called()

	def test_unknown_signed_offer_is_queued_for_public_ivr(self):
		doc=MagicMock()
		doc.status,doc.peer,doc.contact,doc.offer_received="Ringing","opaque.abc",None,0
		event=CallEvent("123","call","connect","USER_INITIATED",doc.peer,"1","v=0","offer")
		with patch.object(ledger,"lock",return_value=doc),patch.object(ledger.frappe,"cache"),patch.object(ledger.frappe,"enqueue") as enqueue:
			ledger.record("a",event)
			enqueue.assert_called_once_with("onechat.calling.ledger.prepare",name=ledger.call_key("a","call"),enqueue_after_commit=True,queue="short",timeout=45,at_front=True)
			self.assertEqual(doc.offer_received,1)

	def test_connect_can_match_explicit_number_after_opaque_ringing(self):
		doc=MagicMock()
		doc.status,doc.peer,doc.contact,doc.offer_received="Ringing","opaque.abc",None,0
		event=CallEvent("123","call","connect","USER_INITIATED",doc.peer,"1","v=0","offer",caller_number="15550001234")
		with patch.object(ledger,"lock",return_value=doc),patch.object(ledger.frappe,"cache"),patch.object(ledger.frappe,"enqueue"),patch.object(ledger,"exact_contact",return_value="C1") as match:
			ledger.record("a",event)
			match.assert_called_once_with("a","15550001234")
			self.assertEqual(doc.contact,"C1")

	def test_terminal_offer_before_preparation_gets_fixed_stage(self):
		doc=MagicMock()
		doc.status,doc.peer,doc.offer_received,doc.prepared,doc.failure_stage,doc.accepted_at="Ringing","opaque.abc",1,0,None,None
		event=CallEvent("123","call","terminate","USER_INITIATED",doc.peer,"1")
		with patch.object(ledger,"lock",return_value=doc),patch.object(ledger.frappe,"cache"),patch.object(ledger.frappe,"enqueue"):
			ledger.record("a",event)
			self.assertEqual(doc.status,"Missed")
			self.assertEqual(doc.failure_stage,"ended_before_preparation")

	def test_dedicated_queues_do_not_share_erp_workers(self):
		from onechat.calling import queues
		with patch.object(ledger.frappe,"conf",{"onechat_voice_dedicated_queues":1}),patch.object(ledger.frappe,"enqueue") as enqueue:
			queues.enqueue_prepare("call")
			queues.enqueue_ivr("call")
			first,second=enqueue.call_args_list
			self.assertEqual(first.kwargs["queue"],"onechat_voice_prepare")
			self.assertEqual(second.kwargs["queue"],"onechat_voice_ivr")
			self.assertFalse(first.kwargs["at_front"])
			self.assertFalse(second.kwargs["at_front"])

	def test_unprovisioned_site_prioritizes_shared_queue(self):
		from onechat.calling import queues
		with patch.object(ledger.frappe,"conf",{}),patch.object(ledger.frappe,"enqueue") as enqueue:
			queues.enqueue_prepare("call")
			queues.enqueue_ivr("call")
			first,second=enqueue.call_args_list
			self.assertEqual(first.kwargs["queue"],"short")
			self.assertEqual(second.kwargs["queue"],"long")
			self.assertTrue(first.kwargs["at_front"])
			self.assertTrue(second.kwargs["at_front"])

	def test_accepted_silent_termination_is_not_completed(self):
		doc=MagicMock()
		doc.status,doc.peer,doc.accepted_at,doc.first_agent_at,doc.ivr_first_prompt_at,doc.failure_stage="IVR","123456789",True,None,None,None
		doc.offer_received=doc.prepared=1
		event=CallEvent("123","call","terminate","USER_INITIATED",doc.peer,"1")
		with patch.object(ledger,"lock",return_value=doc),patch.object(ledger.frappe,"cache"),patch.object(ledger.frappe,"enqueue"):
			ledger.record("a",event)
			self.assertEqual(doc.status,"Failed")
			self.assertEqual(doc.failure_stage,"ended_before_ivr_audio")

	def test_provider_failure_not_masked_by_accepted_status(self):
		doc=MagicMock()
		doc.status,doc.peer,doc.accepted_at,doc.failure_stage="IVR","123456789",True,None
		event=CallEvent("123","call","terminate","USER_INITIATED",doc.peer,"1",termination_status="FAILED")
		with patch.object(ledger,"lock",return_value=doc),patch.object(ledger.frappe,"cache"),patch.object(ledger.frappe,"enqueue"):
			ledger.record("a",event)
			self.assertEqual(doc.status,"Failed")
			self.assertEqual(doc.failure_stage,"provider_terminated_failed")
