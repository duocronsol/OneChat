import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from onechat.calling import unified, ivr
from onechat.calling.graph import GraphError
from onechat.calling.simulator import simulate_graph, clock_value


def node(id, kind, **cfg):
    return {"id": id, "type": "custom", "position": {"x": 0, "y": 0},
            "data": {"nodeType": kind, "config": cfg}}


def edge(source, target, handle="default"):
    return {"source": source, "target": target, "sourceHandle": handle}


def canvas():
    return {"nodes": [
        node("start", "voice_call_trigger", account="account"),
        node("hello", "voice_greeting", prompt="Welcome"),
        node("menu", "voice_menu", prompt="Press one", keys="1", timeout=10, retries=1),
        node("yes", "voice_hangup", prompt="Thank you"),
        node("no", "voice_hangup", prompt="Goodbye"),
    ], "edges": [edge("start","hello"), edge("hello","menu"), edge("menu","yes","digit:1"), edge("menu","no","max_retries")]}


def compile(graph, account=None):
    return unified.compile_graph(graph, lambda team: team=="Support", lambda ref: ref in ("native:Other","legacy"), account)


class TestUnifiedVoice(TestCase):
    def test_native_canvas_compiles_without_changing_source(self):
        graph = canvas()
        original = json.dumps(graph)
        result = compile(graph, "account")
        self.assertEqual(result["entry_node"], "hello")
        self.assertEqual([n["type"] for n in result["nodes"]], ["greeting","menu","hangup","hangup"])
        self.assertEqual(json.dumps(graph), original)

    def test_voice_detection_excludes_existing_chat(self):
        self.assertFalse(unified.has_voice({"nodes":[node("x","message_received"),node("y","send_message")]}))
        self.assertTrue(unified.has_voice(json.dumps(canvas())))
        unified.require_chat_graph({"nodes":[node("x","message_received")]})
        with self.assertRaises(GraphError):
            unified.require_chat_graph(canvas())

    def test_simulation_keypad_paths(self):
        graph = compile(canvas())
        now = clock_value("2026-12-02T12:00:00Z")
        for outcome, target in (("digit:1","yes"),("max_retries","no")):
            result = simulate_graph(graph,[outcome],now,lambda ref:None,lambda team:True)
            self.assertEqual(result["status"],"ended")
            self.assertEqual(result["trace"][-1]["node"],target)
        self.assertEqual(simulate_graph(graph,[],now,lambda ref:None,lambda team:True)["status"],"waiting")

    def test_account_scope(self):
        with self.assertRaisesRegex(GraphError, "account"):
            compile(canvas(),"other")

    def test_mixed_graph_rejected(self):
        g=canvas(); g["nodes"].append(node("chat","send_message"))
        with self.assertRaisesRegex(GraphError,"Mixed"):
            compile(g)

    def test_missing_trigger_rejected(self):
        g=canvas(); g["nodes"][0]=node("start","voice_greeting",prompt="hello")
        with self.assertRaisesRegex(GraphError,"Exactly one"):
            compile(g)

    def test_duplicate_trigger_rejected(self):
        g=canvas(); g["nodes"].append(node("another","voice_call_trigger"))
        with self.assertRaisesRegex(GraphError,"Exactly one"):
            compile(g)

    def test_duplicate_node_rejected(self):
        g=canvas(); g["nodes"].append(g["nodes"][0])
        with self.assertRaises(GraphError):
            compile(g)

    def test_duplicate_ports_rejected(self):
        g=canvas(); g["edges"].append(edge("menu","no","digit:1"))
        with self.assertRaises(GraphError):
            compile(g)

    def test_multiple_entry_paths_rejected(self):
        g=canvas(); g["edges"].append(edge("start","no"))
        with self.assertRaisesRegex(GraphError,"exactly one"):
            compile(g)

    def test_no_incoming_edges_to_trigger(self):
        g=canvas(); g["edges"].append(edge("hello","start"))
        with self.assertRaises(GraphError):
            compile(g)

    def test_arbitrary_edge_expression_rejected(self):
        g=canvas(); g["edges"][1]["data"]={"condition":"arbitrary expression"}
        with self.assertRaisesRegex(GraphError,"explicit voice outcome"):
            compile(g)

    def test_unavailable_team_rejected(self):
        g=canvas(); g["nodes"][-1]=node("no","voice_transfer",team="Unknown",timeout=10)
        with self.assertRaisesRegex(GraphError,"team"):
            compile(g)

    def test_native_jump_namespaced(self):
        g=canvas(); g["nodes"][-1]=node("no","voice_jump",flow="Other")
        self.assertEqual(compile(g)["nodes"][-1]["config"]["flow"],"native:Other")

    def test_legacy_jump_rejected(self):
        g=canvas(); g["nodes"][-1]=node("no","voice_legacy_jump",flow="legacy")
        with self.assertRaisesRegex(GraphError,"retired"): compile(g)

    def test_legacy_callback_blocked(self):
        g=canvas(); g["nodes"][1]=node("hello","voice_legacy_callback")
        with self.assertRaisesRegex(GraphError,"HTTP callbacks"):
            compile(g)

    def test_legacy_import_preserves_execution(self):
        old=compile(canvas())
        copy=unified.import_graph(json.dumps(old))
        new=compile(copy)
        self.assertEqual(old["entry_node"],new["entry_node"])
        self.assertEqual(old["edges"],new["edges"])
        self.assertEqual(old["nodes"],new["nodes"])
        self.assertEqual(copy["nodes"][0]["data"]["nodeType"],unified.TRIGGER)

    def test_unconfigured_native_flow_never_uses_legacy_mapping(self):
        with patch.object(ivr.frappe,"conf",{"onechat_voice_ivr_flows":{"account":"old"}}),patch.object(ivr.frappe,"get_all",return_value=[]):
            self.assertIsNone(ivr.configured_flow("account"))

    def test_native_trigger_routing_ignores_legacy_account_mapping(self):
        row=SimpleNamespace(name="New",graph_json=json.dumps(canvas()))
        with patch.object(ivr.frappe,"get_all",return_value=[row]),patch.object(ivr.frappe.db,"get_value",return_value="Stale") as old:
            self.assertEqual(ivr.configured_flow("account"),"native:New")
            old.assert_not_called()

    def test_specific_trigger_precedes_global_and_linked(self):
        def row(name, cfg):
            g=canvas()
            trigger=next(n for n in g["nodes"] if unified.kind(n)==unified.TRIGGER)
            trigger["data"]["config"]=cfg
            return SimpleNamespace(name=name,graph_json=json.dumps(g))
        rows=[row("Global",{}),row("Specific",{"account":"account"}),row("Other",{"account":"other"}),row("Linked",{"account":"account","entry_mode":"linked"})]
        self.assertEqual(ivr.select_incoming("account",rows),"native:Specific")
        self.assertEqual(ivr.select_incoming("different",rows),"native:Global")
        self.assertIsNone(ivr.select_incoming("different",rows[1:]))

    def test_equal_priority_trigger_conflict_fails_closed(self):
        rows=[SimpleNamespace(name=n,graph_json=json.dumps(canvas())) for n in ("First","Second")]
        with self.assertRaisesRegex(ValueError,"Multiple incoming call triggers"):
            ivr.select_incoming("account",rows)

    def test_invalid_entry_mode_rejected(self):
        g=canvas()
        next(n for n in g["nodes"] if unified.kind(n)==unified.TRIGGER)["data"]["config"]["entry_mode"]="invalid"
        with self.assertRaisesRegex(GraphError,"entry mode"):
            compile(g)

    def test_snapshot_freezes_native_version(self):
        graph=compile(canvas()); graph["published_version"]=4
        with patch.object(unified,"published_graph",return_value=graph) as read:
            self.assertEqual(ivr.snapshot("account","native:New")["native:New"]["published_version"],4)
            read.assert_called_once_with("New","account")

    def test_inactive_native_flow_cannot_route(self):
        import frappe
        with patch.object(frappe.db,"get_value",return_value=SimpleNamespace(is_active=0,trigger_type=unified.TRIGGER_TYPE,published_version=2,graph_json=json.dumps(canvas()))):
            with self.assertRaises(GraphError):
                unified.published_graph("New")

    def test_transfer_success_continuation_blocked(self):
        g=canvas(); g["nodes"][-1]=node("no","voice_transfer",team="Support",timeout=30)
        g["edges"].append(edge("no","yes","completed"))
        with self.assertRaisesRegex(GraphError,"ends IVR"):
            compile(g)

    def test_hidden_keypad_branch_rejected(self):
        g=canvas(); g["nodes"][2]["data"]["config"]["keys"]="2"
        with self.assertRaisesRegex(GraphError,"Visible keys"):
            compile(g)

    def test_legacy_api_copy_does_not_create_or_activate(self):
        from onechat.calling import unified_api
        import frappe
        legacy = compile(canvas())
        row=SimpleNamespace(name="old",flow_name="Existing IVR",published_json=json.dumps(legacy),draft_json=json.dumps(legacy))
        with patch.object(unified_api,"guard"), patch.object(unified_api,"require_read") as read, patch.object(unified_api,"require") as create, patch.object(frappe,"get_doc",return_value=row) as get:
            result=unified_api.import_legacy("old","published")
            read.assert_called_once_with("OneChat IVR Flow","old")
            create.assert_called_once_with("OneChat Flow","create")
            get.assert_called_once_with("OneChat IVR Flow","old")
            self.assertEqual(result["flow_name"],"Existing IVR (unified)")
            self.assertEqual(compile(result["graph"]),legacy)

    def test_legacy_api_requires_document_permission(self):
        from onechat.calling import unified_api
        import frappe
        with patch.object(unified_api,"guard"), patch.object(unified_api,"require_read",side_effect=PermissionError), patch.object(frappe,"get_doc") as get:
            with self.assertRaises(PermissionError):
                unified_api.import_legacy("hidden","published")
            get.assert_not_called()

    def test_published_native_graph_checks_archived_revision(self):
        import frappe
        raw=json.dumps(canvas())
        row=SimpleNamespace(is_active=1,trigger_type=unified.TRIGGER_TYPE,published_version=2,graph_json=raw)
        rev=SimpleNamespace(trigger_type=unified.TRIGGER_TYPE,graph_json=raw)
        with patch.object(frappe.db,"get_value",side_effect=[row,rev]),patch.object(unified,"validate_native",return_value=compile(canvas())):
            self.assertEqual(unified.published_graph("New")["published_version"],2)

    def test_published_native_graph_refuses_missing_or_mismatched_revision(self):
        import frappe
        row=SimpleNamespace(is_active=1,trigger_type=unified.TRIGGER_TYPE,published_version=2,graph_json=json.dumps(canvas()))
        for revision in (None,SimpleNamespace(trigger_type=unified.TRIGGER_TYPE,graph_json="{}")):
            with patch.object(frappe.db,"get_value",side_effect=[row,revision]),patch.object(unified,"validate_native") as validate:
                with self.assertRaises(GraphError):
                    unified.published_graph("New")
                validate.assert_not_called()

    def test_mapped_and_archived_flow_deletion_rejected(self):
        import frappe
        # Native account mapping and archived revision are durable DB records;
        # the retired site-config mapping is no longer used for this guard.
        for doctype in ("OneChat Account", "Automation Flow Version", "OneChat Call Invitation"):
            with patch.object(frappe.db,"exists",side_effect=lambda dt,*a,**k: dt==doctype),patch.object(frappe.db,"table_exists",return_value=True):
                with self.assertRaises(frappe.ValidationError): unified.require_deletable("New")
        with patch.object(frappe.db,"exists",return_value=False),patch.object(frappe.db,"table_exists",return_value=True):
            unified.require_deletable("Chat")

    def test_literal_speech_does_not_accept_dynamic_variables(self):
        g=canvas()
        g["nodes"][1]["data"]["config"]["prompt"]="{{customer.name}}"
        with self.assertRaises(GraphError):
            compile(g)

    def test_duplicate_or_invalid_visible_keys_rejected(self):
        for keys in ("11", "a", ["1"]):
            g=canvas(); g["nodes"][2]["data"]["config"]["keys"]=keys
            with self.assertRaises(GraphError): compile(g)
