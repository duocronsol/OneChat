"""Account configuration, retirement and readiness regressions."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch
import frappe
from onechat.calling import settings as s, ledger, ivr
from onechat.calling.signaling import SignalError


class TestCallSettings(TestCase):
    def test_emergency_stop_precedes_db(self):
        with patch.object(frappe,"conf",{"onechat_voice_emergency_stop":1}),patch.object(frappe.db,"has_column") as col:
            self.assertEqual(s.enabled_accounts(),[])
            self.assertFalse(s.account_enabled("account"))
            col.assert_not_called()

    def test_old_global_flags_cannot_activate_account(self):
        with patch.object(frappe,"conf",{"onechat_voice_enabled":1,"onechat_voice_staging_enabled":1,"onechat_voice_accounts":["account"]}),patch.object(frappe.db,"has_column",return_value=True),patch.object(frappe.db,"exists",return_value=False):
            self.assertFalse(s.account_enabled("account"))

    def test_unmigrated_schema_disables_voice(self):
        with patch.object(frappe,"conf",{}),patch.object(frappe.db,"has_column",return_value=False):
            self.assertEqual(s.enabled_accounts(),[])
            self.assertFalse(s.account_enabled("account"))
            self.assertFalse(s.feature("account","voice_cta"))

    def test_account_filter_scoped(self):
        with patch.object(frappe,"conf",{}),patch.object(frappe.db,"has_column",return_value=True),patch.object(frappe.db,"exists",return_value=True) as exists:
            self.assertTrue(s.account_enabled("account"))
            exists.assert_called_once_with(s.ACCOUNT,{"name":"account","channel":"WhatsApp","status":"Active","voice_enabled":1})

    def test_feature_is_allowlisted(self):
        with patch.object(frappe.db,"get_value",return_value=1) as get,patch.object(frappe.db,"has_column",return_value=True):
            self.assertFalse(s.feature("account","token"))
            get.assert_not_called()
            self.assertTrue(s.feature("account","voice_cta"))
            get.assert_called_once_with(s.ACCOUNT,"account","voice_cta")

    def test_feature_dependencies(self):
        for bad in ({"voice_correlation":1},{"voice_invitation_route":1},{"voice_cta":1,"voice_invitation_route":1},{"token":"x"}):
            with self.assertRaises(frappe.ValidationError):s.normalize_features(bad)
        valid=s.normalize_features({"voice_cta":1,"voice_correlation":1,"voice_invitation_route":1})
        self.assertEqual(valid["voice_invitation_route"],1)
        self.assertEqual(valid["voice_chat_handoff"],0)

    def test_all_defaults_disabled(self):
        self.assertEqual(s.normalize_features({}),dict.fromkeys(s.FEATURES,0))

    def test_non_admin_cannot_read_settings(self):
        with patch("onechat.workspace.session.require_admin",side_effect=PermissionError),patch.object(frappe,"get_doc") as get:
            with self.assertRaises(PermissionError):s.get_settings("account")
            get.assert_not_called()

    def test_legacy_runtime_rejected(self):
        with self.assertRaisesRegex(SignalError,"retired"):
            ivr.snapshot("account","old")

    def test_no_secret_means_no_probe(self):
        with patch.object(frappe,"conf",{"onechat_voice_url":"http://127.0.0.1:8765"}),patch("onechat.calling.client.request_voice") as request:
            self.assertFalse(s.probe_media())
            request.assert_not_called()

    def test_disabled_save_does_not_probe_provider(self):
        doc=MagicMock();doc.voice_flow="New";doc.modified="same";doc.get.return_value=0
        with patch.object(s,"guard",return_value=doc),patch.object(frappe,"get_doc",return_value=doc),patch.object(s,"readiness") as ready,patch.object(frappe.db,"set_value") as write:
            self.assertFalse(s.save("account","New",0)["enabled"])
            ready.assert_not_called()
            self.assertEqual(write.call_args.args[2]["voice_enabled"],0)

    def test_blocked_readiness_does_not_enable(self):
        doc=MagicMock();doc.voice_flow="New"
        with patch.object(s,"guard",return_value=doc),patch.object(ivr,"snapshot",return_value={"native:New":{}}),patch.object(s,"readiness",return_value={"ready":False}),patch.object(frappe.db,"set_value") as write:
            with self.assertRaises(frappe.ValidationError):s.save("account","New",1)
            write.assert_not_called()

    def test_cannot_enable_without_matching_native_trigger(self):
        doc=MagicMock()
        with patch.object(s,"guard",return_value=doc),patch.object(s,"readiness",return_value={"ready":False}) as ready:
            with self.assertRaises(frappe.ValidationError):s.save("account",None,1)
            ready.assert_called_once_with(doc,None,live=True)

    def test_enable_uses_resolved_trigger_not_legacy_field(self):
        doc=MagicMock();doc.modified="same";doc.get.return_value=0
        with patch.object(s,"guard",return_value=doc),patch.object(s,"readiness",return_value={"ready":True,"flow":"Resolved"}),patch.object(frappe,"get_doc",return_value=doc),patch.object(frappe.db,"set_value") as write:
            self.assertEqual(s.save("account","Stale",1)["flow"],"Resolved")
            self.assertNotIn("voice_flow",write.call_args.args[2])

    def test_no_implicit_provider_call_for_non_meta_url(self):
        self.assertEqual(s.provider_checks(SimpleNamespace(url="https://example.invalid")),{"provider":False,"subscription":False,"calls_field":None})

    def test_deployment_check_never_probes_missing_config(self):
        from onechat.calling import deployment
        with patch.object(frappe,"conf",{}),patch.object(frappe.db,"has_column",return_value=True),patch.object(s,"probe_media") as probe:
            result=deployment.check()
            self.assertTrue(result["schema"])
            self.assertFalse(result["media_authenticated"])
            probe.assert_not_called()

    def test_migrate_diagnostic_failure_does_not_break_messaging_install(self):
        from onechat.calling import deployment
        with patch.object(deployment,"check",side_effect=RuntimeError),patch("onechat.workspace.communication_health.infrastructure",side_effect=RuntimeError),patch("builtins.print") as report:
            deployment.after_sync()
            report.assert_any_call("OneChat realtime: infrastructure preflight unavailable.")
            report.assert_any_call("OneChat calling: deployment preflight unavailable; check account calling readiness.")

    def test_migration_only_imports_native_selection_and_preferences(self):
        from onechat.patches import migrate_native_call_settings as migration
        config={"onechat_voice_unified_flows":{"account":"New"},"onechat_voice_ivr_flows":{"legacy":"Old"},
            "onechat_voice_enabled":1,"onechat_voice_staging_enabled":1,"onechat_voice_rotation_accounts":["account"],
            "onechat_voice_cta_accounts":["account"],"onechat_voice_correlated_invitation_accounts":["account"]}
        with patch.object(frappe,"conf",config),patch.object(frappe,"get_all",return_value=["account","legacy"]),patch.object(frappe.db,"get_value",return_value=None),patch.object(ivr,"snapshot",return_value={"native:New":{}}),patch.object(frappe.db,"set_value") as write:
            migration.execute()
            values=write.call_args_list[0].args[2]
            self.assertEqual(values["voice_flow"],"New")
            self.assertEqual(values["voice_enabled"],0)
            self.assertEqual(values["voice_rotation"],1)
            self.assertEqual(values["voice_correlation"],1)
            self.assertNotIn("voice_flow",write.call_args_list[1].args[2])

    def test_migration_does_not_overwrite_existing_selection(self):
        from onechat.patches import migrate_native_call_settings as migration
        with patch.object(frappe,"conf",{"onechat_voice_unified_flows":{"account":"Old"}}),patch.object(frappe,"get_all",return_value=["account"]),patch.object(frappe.db,"get_value",return_value="New"),patch.object(frappe.db,"set_value") as write:
            migration.execute()
            write.assert_not_called()

    def test_media_readiness_distinguishes_missing_endpoint_and_authentication(self):
        for conf, expected in (({}, "endpoint"), ({"onechat_voice_url":"http://127.0.0.1:8765"}, "authentication")):
            with patch.object(frappe,"conf",conf),patch.object(s,"probe_media") as probe:
                state,detail=s.media_readiness(live=True)
                self.assertEqual(state,"blocked")
                self.assertIn(expected,detail)
                probe.assert_not_called()

    def test_media_readiness_offline_does_not_probe(self):
        with patch.object(frappe,"conf",{"onechat_voice_url":"http://127.0.0.1:8765","onechat_voice_secret":"x"*32}),patch.object(s,"probe_media") as probe:
            self.assertEqual(s.media_readiness()[0],"unchecked")
            probe.assert_not_called()

    def test_media_readiness_live_failure_and_success(self):
        with patch.object(frappe,"conf",{"onechat_voice_url":"http://127.0.0.1:8765","onechat_voice_secret":"x"*32}),patch.object(s,"probe_media",side_effect=[False,True]) as probe:
            self.assertEqual(s.media_readiness(True)[0],"blocked")
            state,detail=s.media_readiness(True)
            self.assertEqual(state,"ok")
            self.assertIn("not verified",detail)
            self.assertEqual(probe.call_count,2)

    def test_deployment_reports_only_fixed_configuration_code(self):
        from onechat.calling import deployment
        with patch.object(frappe,"conf",{"onechat_voice_url":"http://127.0.0.1:8765","onechat_voice_secret":"short"}),patch.object(frappe.db,"has_column",return_value=True),patch.object(s,"probe_media") as probe:
            result=deployment.check()
            self.assertEqual(result["media_configuration"],"missing_authentication")
            self.assertFalse(result["media_configured"])
            self.assertNotIn("short",str(result))
            self.assertNotIn("127.0.0.1",str(result))
            probe.assert_not_called()

    def test_receipt_status_distinguishes_offer_from_accept(self):
        self.assertEqual(s.receipt_status(None)[0],"warning")
        row=SimpleNamespace(status="Missed",creation="test",contact=None,offer_received=1,prepared=0,provider_accepted=0)
        state,detail=s.receipt_status(row)
        self.assertEqual(state,"warning")
        self.assertIn("Signed incoming offer received",detail)
        self.assertIn("public IVR",detail)
        row.prepared=row.provider_accepted=1
        self.assertEqual(s.receipt_status(row)[0],"warning")
        row.status="Completed"
        self.assertEqual(s.receipt_status(row)[0],"ok")

    def test_receipt_status_uses_fixed_failure_messages(self):
        row=SimpleNamespace(status="Failed",creation="test",contact="private-contact",offer_received=1,prepared=0,provider_accepted=0,failure_stage="provider_accept")
        state,detail=s.receipt_status(row)
        self.assertEqual(state,"warning")
        self.assertIn("Provider accept did not complete",detail)
        self.assertNotIn("private-contact",detail)
        row.failure_stage="sensitive provider error"
        self.assertNotIn(row.failure_stage,s.receipt_status(row)[1])

    def test_media_negotiation_requires_configuration_and_live_control(self):
        with patch.object(frappe,"conf",{}),patch("onechat.calling.client.request_voice") as req:
            self.assertFalse(s.probe_media_negotiation())
            req.assert_not_called()
        with patch.object(s,"probe_media_negotiation") as probe:
            self.assertEqual(s.negotiation_readiness(True,"blocked")[0],"blocked")
            self.assertEqual(s.negotiation_readiness(False,"ok")[0],"unchecked")
            probe.assert_not_called()

    def test_media_negotiation_requires_candidate_and_closes_session(self):
        conf={"onechat_voice_url":"http://127.0.0.1:8765","onechat_voice_secret":"x"*32}
        with patch.object(frappe,"conf",conf),patch.object(frappe,"local",SimpleNamespace(site="site.example"),create=True),patch("onechat.calling.client.request_voice",side_effect=[{"sdp":"v=0\r\na=candidate:1 1 UDP 1 192.0.2.1 1234 typ host\r\n"},{"ok":True}]) as req:
            self.assertTrue(s.probe_media_negotiation())
            first,second=[x.args for x in req.call_args_list]
            self.assertEqual(first[:3],second[:3])
            self.assertEqual(first[3],"caller_offer")
            self.assertNotIn("a=candidate:",first[4])
            self.assertEqual(second[3],"close")
        with patch.object(frappe,"conf",conf),patch.object(frappe,"local",SimpleNamespace(site="site.example"),create=True),patch("onechat.calling.client.request_voice",side_effect=[{"sdp":"v=0\r\n"},{"ok":True}]) as req:
            self.assertFalse(s.probe_media_negotiation())
            self.assertEqual(req.call_count,2)

    def test_media_negotiation_cleans_failed_offer_and_requires_cleanup(self):
        conf={"onechat_voice_url":"http://127.0.0.1:8765","onechat_voice_secret":"x"*32}
        with patch.object(frappe,"conf",conf),patch.object(frappe,"local",SimpleNamespace(site="site.example"),create=True),patch("onechat.calling.client.request_voice",side_effect=[SignalError("private detail"),{"ok":True}]) as req:
            self.assertFalse(s.probe_media_negotiation())
            self.assertEqual(req.call_count,2)
        with patch.object(frappe,"conf",conf),patch.object(frappe,"local",SimpleNamespace(site="site.example"),create=True),patch("onechat.calling.client.request_voice",side_effect=[{"sdp":"v=0\r\na=candidate:test\r\n"},SignalError("cleanup")]):
            self.assertFalse(s.probe_media_negotiation())

    def test_negotiation_readiness_is_fixed_and_deployment_checks_both(self):
        from onechat.calling import deployment
        with patch.object(s,"probe_media_negotiation",side_effect=[False,True]) as probe:
            self.assertEqual(s.negotiation_readiness(True,"ok")[0],"blocked")
            self.assertEqual(s.negotiation_readiness(True,"ok")[0],"ok")
            self.assertEqual(probe.call_count,2)
        with patch.object(s,"media_configuration",return_value="configured"),patch.object(s,"probe_media",return_value=False),patch.object(s,"probe_media_negotiation") as probe,patch.object(frappe.db,"has_column",return_value=True),patch.object(frappe,"conf",{}):
            self.assertFalse(deployment.check()["media_negotiated"])
            probe.assert_not_called()
        with patch.object(s,"media_configuration",return_value="configured"),patch.object(s,"probe_media",return_value=True),patch.object(s,"probe_media_negotiation",return_value=True),patch.object(frappe.db,"has_column",return_value=True),patch.object(frappe,"conf",{}):
            self.assertTrue(deployment.check()["media_negotiated"])

    def test_published_prompt_readiness_checks_unique_assets(self):
        graphs={"native:a":{"nodes":[{"type":"greeting","config":{"prompt":"Welcome"}},
            {"type":"menu","config":{"prompt":"Welcome"}},{"type":"hangup","config":{"prompt":"Goodbye"}}]}}
        with patch.object(frappe,"local",SimpleNamespace(site="site.example"),create=True),patch("onechat.calling.client.request_voice",return_value={"cached":2,"invalid":0,"missing":0}) as req:
            state,detail=s.prompt_asset_readiness(True,"ok",graphs)
            self.assertEqual(state,"ok")
            self.assertEqual(req.call_args.kwargs["prompts"],["Goodbye","Welcome"])
            self.assertNotIn("Welcome",detail)

    def test_published_prompt_readiness_distinguishes_invalid_missing_and_old_engine(self):
        graphs={"native:a":{"nodes":[{"type":"greeting","config":{"prompt":"Welcome"}}]}}
        with patch.object(frappe,"local",SimpleNamespace(site="site.example"),create=True),patch("onechat.calling.client.request_voice",side_effect=[{"cached":0,"missing":0,"invalid":1},{"cached":0,"missing":1,"invalid":0},SignalError("private")]):
            self.assertEqual(s.prompt_asset_readiness(True,"ok",graphs)[0],"blocked")
            self.assertEqual(s.prompt_asset_readiness(True,"ok",graphs)[0],"warning")
            self.assertEqual(s.prompt_asset_readiness(True,"ok",graphs)[0],"warning")

    def test_prompt_checks_do_not_run_without_live_media(self):
        with patch("onechat.calling.client.request_voice") as req:
            self.assertEqual(s.prompt_asset_readiness(False,"ok",{})[0],"unchecked")
            self.assertEqual(s.prompt_asset_readiness(True,"blocked",{})[0],"blocked")
            req.assert_not_called()
