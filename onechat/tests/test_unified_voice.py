"""Native canvas contract, permission and call-routing regression tests."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch
from onechat.calling import unified as u, unified_api as api, ivr, ledger
from onechat.calling.graph import GraphError
from onechat.calling.simulator import simulate_graph


def n(id, kind, **cfg):
	return {"id": id, "type": "custom", "position": {"x": 0, "y": 0},
		"data": {"nodeType": kind, "config": cfg}}


def e(source, target, handle=None):
	return {"source": source, "target": target, "sourceHandle": handle}


def graph():
	return {"nodes": [n("start", u.TRIGGER), n("hello", "voice_speak", prompt="Welcome"),
		n("menu", "voice_menu", prompt="Press one", keys="1", timeout=10, retries=1),
		n("goodbye", "voice_hangup", prompt="Thank you"), n("timeout", "voice_hangup", prompt="Try again")],
		"edges": [e("start", "hello"), e("hello", "menu"), e("menu", "goodbye", "digit:1"), e("menu", "timeout", "max_retries")]}


def compile(raw):
	return u.compile_voice(raw, lambda team: team == "Support")


class TestUnifiedVoice(TestCase):
	def test_compiler_matches_native_shape(self):
		g = compile(json.dumps(graph()))
		self.assertEqual(g["entry_node"], "hello")
		self.assertEqual([n["type"] for n in g["nodes"]], ["greeting","menu","hangup","hangup"])
		self.assertNotIn("keys",g["nodes"][1]["config"])
		self.assertEqual(g["edges"][1]["condition"],"digit:1")

	def test_compilation_does_not_mutate_editor_graph(self):
		g = graph()
		before = json.dumps(g)
		compile(g)
		self.assertEqual(json.dumps(g), before)

	def test_voice_detection_does_not_change_legacy_chat(self):
		g = {"nodes": [n("start", "message_received"),n("message","send_message",text="Hi")], "edges":[]}
		self.assertFalse(u.contains_voice(g))
		self.assertIsNone(u.validate_native(g,"WhatsApp Incoming",lambda _:True))
		self.assertTrue(u.contains_voice(graph()))
		self.assertTrue(u.contains_voice({"nodes":[n("future","voice_call_customer")]}))

	def test_mixed_channel_rejected(self):
		g=graph(); g["nodes"].append(n("chat","send_message",text="Hi"))
		with self.assertRaises(GraphError): compile(g)
		with self.assertRaises(GraphError): u.validate_native(graph(),"WhatsApp Incoming",lambda _:True)

	def test_wrong_trigger_type_rejected(self):
		with self.assertRaises(GraphError): u.validate_native({"nodes":[n("chat","message_received")],"edges":[]},u.TRIGGER_TYPE,lambda _:True)

	def test_requires_one_trigger(self):
		g=graph(); g["nodes"].append(n("second",u.TRIGGER))
		with self.assertRaises(GraphError): compile(g)

	def test_requires_one_entry(self):
		g=graph(); g["edges"].append(e("start","goodbye"))
		with self.assertRaises(GraphError): compile(g)

	def test_duplicate_handle_rejected(self):
		g=graph(); g["edges"].append(e("menu","timeout","digit:1"))
		with self.assertRaises(GraphError): compile(g)

	def test_invalid_edge_endpoint(self):
		g=graph(); g["edges"].append(e("menu","missing","default"))
		with self.assertRaises(GraphError): compile(g)

	def test_no_back_edge_to_trigger(self):
		g=graph(); g["edges"].append(e("menu","start","default"))
		with self.assertRaises(GraphError): compile(g)

	def test_no_condition_expression(self):
		g=graph(); g["edges"][0]["data"]={"condition":"True"}
		with self.assertRaises(GraphError): compile(g)

	def test_keypad_requires_configured_key(self):
		g=graph(); g["edges"][2]["sourceHandle"]="digit:2"
		with self.assertRaises(GraphError): compile(g)

	def test_invalid_keypad_config(self):
		for keys in ("11","a","", ["1"]):
			g=graph(); g["nodes"][2]["data"]["config"]["keys"]=keys
			with self.assertRaises(GraphError): compile(g)

	def test_prompt_not_dynamic(self):
		g=graph(); g["nodes"][1]["data"]["config"]["prompt"]="{{customer.name}}"
		with self.assertRaises(GraphError): compile(g)

	def test_unknown_config_rejected(self):
		g=graph(); g["nodes"][1]["data"]["config"]["url"]="https://example.test"
		with self.assertRaises(GraphError): compile(g)

	def test_future_voice_node_not_executable(self):
		g=graph(); g["nodes"][1]["data"]["nodeType"]="voice_call_customer"
		with self.assertRaises(GraphError): compile(g)

	def test_disconnected_node_rejected(self):
		g=graph(); g["nodes"].append(n("extra","voice_hangup"))
		with self.assertRaises(GraphError): compile(g)

	def test_size_limit(self):
		g=graph(); g["nodes"][1]["data"]["config"]["prompt"]="x"*140000
		with self.assertRaises(GraphError): compile(g)

	def test_gather_preserves_bounded_numeric_configuration(self):
		g={"nodes":[n("start",u.TRIGGER),n("gather","voice_gather",prompt="Enter digits",digits=3,timeout=10),n("end","voice_hangup")],"edges":[e("start","gather"),e("gather","end","default")]}
		self.assertEqual(compile(g)["nodes"][0]["config"]["digits"],3)
		g["nodes"][1]["data"]["config"]["digits"]=13
		with self.assertRaises(GraphError): compile(g)

	def test_hours_conversion(self):
		g={"nodes":[n("start",u.TRIGGER),n("hours","voice_hours",timezone="Asia/Dubai",start="09:00",end="18:00",days="0,1,2,3,4"),n("end","voice_hangup")],"edges":[e("start","hours"),e("hours","end","default")]}
		self.assertEqual(compile(g)["nodes"][0]["config"]["days"],[0,1,2,3,4])
		g["nodes"][1]["data"]["config"]["days"]="Monday"
		with self.assertRaises(GraphError): compile(g)

	def test_transfer_requires_authorized_team(self):
		g={"nodes":[n("start",u.TRIGGER),n("transfer","voice_transfer",team="Support",timeout=30),n("end","voice_hangup")],"edges":[e("start","transfer"),e("transfer","end","no_answer")]}
		self.assertEqual(compile(g)["nodes"][0]["type"],"transfer")
		g["nodes"][1]["data"]["config"]["team"]="Finance"
		with self.assertRaises(GraphError): compile(g)

	def test_transfer_completed_cannot_silently_continue(self):
		g={"nodes":[n("start",u.TRIGGER),n("transfer","voice_transfer",team="Support",timeout=30),n("end","voice_hangup")],"edges":[e("start","transfer"),e("transfer","end","completed")]}
		with self.assertRaises(GraphError): compile(g)

	def test_legacy_round_trip(self):
		legacy=compile(graph())
		editor=u.import_legacy(legacy)
		self.assertEqual(compile(editor),legacy)
		self.assertEqual(editor["nodes"][0]["data"]["nodeType"],u.TRIGGER)

	def test_legacy_linked_flow_not_silently_dropped(self):
		legacy={"version":2,"entry_node":"jump","nodes":[{"id":"jump","type":"goto_flow","config":{"flow":"other"}}],"edges":[]}
		with self.assertRaises(GraphError): u.import_legacy(legacy)

	def test_simulator_key_and_timeout(self):
		g=compile(graph())
		for outcome,target in [("digit:1","goodbye"),("max_retries","timeout")]:
			result=simulate_graph(g,[outcome],datetime.now(timezone.utc),lambda _:None,lambda _:True)
			self.assertEqual(result["trace"][-1]["node"],target)
			self.assertEqual(result["status"],"ended")
		self.assertEqual(simulate_graph(g,[],datetime.now(timezone.utc),lambda _:None,lambda _:True)["status"],"waiting")

	def test_native_routing_is_explicit(self):
		with patch.object(ledger.frappe,"conf",{"onechat_voice_native_flows":{"account":"native"},"onechat_voice_ivr_flows":{"other":"legacy"}}):
			self.assertEqual(u.configured_native("account"),"native")
			self.assertIsNone(u.configured_native("other"))
			self.assertEqual(ivr.configured_flow("other"),"legacy")

	def test_snapshot_reads_only_active_published_definition(self):
		row=SimpleNamespace(is_active=1,trigger_type=u.TRIGGER_TYPE,graph_json=json.dumps(graph()),published_version=4)
		revision=SimpleNamespace(graph_json=row.graph_json,trigger_type=u.TRIGGER_TYPE)
		with patch.object(ledger.frappe.db,"get_value",side_effect=lambda dt,*args,**kwargs: row if dt==u.FLOW else revision):
			frozen=u.frozen_native("account","native",lambda *_:True)
			self.assertEqual(frozen["published_version"],4)
			row.graph_json="{}"
			self.assertEqual(frozen["entry_node"],"hello")
			row.is_active=0
			with self.assertRaises(GraphError): u.frozen_native("account","native",lambda *_:True)

	def test_snapshot_refuses_invalid_account_team(self):
		row=SimpleNamespace(is_active=1,trigger_type=u.TRIGGER_TYPE,graph_json=json.dumps({"nodes":[n("start",u.TRIGGER),n("t","voice_transfer",team="Support",timeout=30)],"edges":[e("start","t")]}),published_version=1)
		revision=SimpleNamespace(graph_json=row.graph_json,trigger_type=u.TRIGGER_TYPE)
		with patch.object(ledger.frappe.db,"get_value",side_effect=lambda dt,*args,**kwargs: row if dt==u.FLOW else revision):
			with self.assertRaises(GraphError): u.frozen_native("account","native",lambda *_:False)

	def test_simulator_requires_admin_before_compilation(self):
		with patch.object(api,"guard",side_effect=PermissionError),patch.object(api,"compile_voice") as compiler:
			with self.assertRaises(PermissionError): api.simulate(json.dumps(graph()))
			compiler.assert_not_called()

	def test_legacy_import_checks_source_permission(self):
		doc=MagicMock()
		doc.check_permission.side_effect=PermissionError
		with patch.object(api,"guard"),patch.object(api,"require"),patch.object(api.frappe,"get_doc",return_value=doc),patch.object(api,"import_legacy") as convert:
			with self.assertRaises(PermissionError): api.import_draft("legacy")
			convert.assert_not_called()

	def test_import_returns_inactive_editor_data_without_database_writes(self):
		doc=MagicMock()
		doc.flow_name="Legacy"
		doc.draft_json=json.dumps(compile(graph()))
		doc.published_json=None
		with patch.object(api,"guard"),patch.object(api,"require"),patch.object(api.frappe,"get_doc",return_value=doc):
			result=api.import_draft("legacy")
			self.assertEqual(result["trigger_type"],u.TRIGGER_TYPE)
			self.assertEqual(result["flow_name"],"Legacy (unified)")
			self.assertEqual(compile(result["graph"]),compile(graph()))
			doc.save.assert_not_called()

	def test_native_prepare_uses_native_snapshot_and_preserves_legacy_link(self):
		doc=MagicMock()
		doc.status,doc.prepared,doc.contact,doc.account,doc.phone_id,doc.call_id="Ringing",0,"C1","account","123","call"
		account=SimpleNamespace(phone_id="123")
		frozen=compile(graph()); frozen["published_version"]=2
		with patch.object(ledger,"enabled",return_value=True),patch.object(ledger,"account_enabled",return_value=True),patch.object(ledger,"lock",return_value=doc),patch.object(ledger.frappe,"get_doc",return_value=account),patch.object(ledger,"control",return_value={"sdp":"v=0"}),patch("onechat.calling.meta.send") as send,patch.object(u,"configured_native",return_value="native"),patch.object(u,"frozen_native",return_value=frozen),patch.object(ivr,"snapshot") as legacy,patch.object(ledger.frappe,"enqueue"),patch.object(ledger.frappe,"cache") as cache:
			cache.return_value.get_value.return_value="v=0"
			ledger.prepare("call-name")
			self.assertEqual(doc.automation_flow,"native")
			self.assertIsNone(doc.ivr_flow)
			self.assertEqual(doc.ivr_revision,2)
			self.assertEqual(doc.status,"IVR")
			legacy.assert_not_called()
			self.assertEqual(send.call_count,2)


	def test_snapshot_refuses_unarchived_or_mismatched_publication(self):
		row=SimpleNamespace(is_active=1,trigger_type=u.TRIGGER_TYPE,graph_json=json.dumps(graph()),published_version=1)
		for revision in (None,SimpleNamespace(graph_json="{}",trigger_type=u.TRIGGER_TYPE)):
			with patch.object(ledger.frappe.db,"get_value",side_effect=[row,revision]):
				with self.assertRaises(GraphError): u.frozen_native("account","native",lambda *_:True)

	def test_mapped_native_definition_not_deletable(self):
		with patch.object(ledger.frappe,"conf",{"onechat_voice_native_flows":{"account":"native"}}):
			with self.assertRaises(PermissionError): u.require_deletable("native")

	def test_published_history_not_deletable_even_unmapped(self):
		with patch.object(ledger.frappe,"conf",{}),patch.object(ledger.frappe.db,"exists",return_value=True):
			with self.assertRaises(PermissionError): u.require_deletable("native")

	def test_normal_flow_deletion_unchanged(self):
		with patch.object(ledger.frappe,"conf",{}),patch.object(ledger.frappe.db,"exists",return_value=False):
			u.require_deletable("chat")

	def test_legacy_import_prefers_saved_publication(self):
		doc=MagicMock()
		doc.flow_name="Legacy"
		doc.draft_json="{}"
		doc.published_json=json.dumps(compile(graph()))
		with patch.object(api,"guard"),patch.object(api,"require"),patch.object(api.frappe,"get_doc",return_value=doc):
			self.assertEqual(compile(api.import_draft("legacy")["graph"]),compile(graph()))
			with self.assertRaises(PermissionError): api.import_draft("legacy","draft")
