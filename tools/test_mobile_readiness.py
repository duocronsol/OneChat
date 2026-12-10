import pathlib,sys,unittest
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import mobile_readiness as m

def raw(status="permanent",**kw):
    return {"messaging_product":"whatsapp","permission":{"status":status,**kw},"actions":[{"action_name":"start_call","can_perform_action":True}]}

class MobileReadinessTest(unittest.TestCase):
    def test_permanent_is_an_observation_not_an_explicit_grant(self):
        self.assertEqual(m.sanitized(raw(),100),{"status":"permanent","can_call":True,"can_request":False})
        self.assertEqual(m.blocked("ownership_required")["activation_available"],False)
    def test_temporary_expiry_before_cache_ttl(self):
        result=m.sanitized(raw("temporary",expiration_time=110),100)
        observed=m.observation({**result,"checked_at":100},101)
        self.assertEqual(observed["valid_until"],110)
        self.assertIsNone(m.observation(observed,110))
        self.assertEqual(m.sanitized(raw("temporary",expiration_time=100),100)["can_call"],False)
    def test_observation_expiry_and_clock_skew(self):
        row={"status":"permanent","can_call":True,"checked_at":100}
        self.assertIsNone(m.observation(row,99))
        self.assertIsNone(m.observation(row,160))
        self.assertEqual(m.observation(row,159)["valid_until"],160)
    def test_malformed_and_unbounded_fields_are_not_exposed(self):
        for value in (None,[],{},{"status":[],"checked_at":100},{"status":"permanent","checked_at":True},{"status":"temporary","checked_at":100}):
            self.assertIsNone(m.observation(value,100))
        row=m.observation({"status":"permanent","checked_at":100,"can_call":"true","can_request":True,
            "number":"private","secret":"private","reason":"raw_error"},100)
        self.assertEqual(row,{"status":"permanent","checked_at":100,"valid_until":160,"can_call":False,"can_request":True})
    def test_provider_limit_and_duplicate_action_fail_closed(self):
        data=raw();data["actions"][0]["limits"]=[{"current_usage":1,"max_allowed":1}]
        self.assertFalse(m.sanitized(data,100)["can_call"])
        data=raw();data["actions"]*=2
        self.assertFalse(m.sanitized(data,100)["can_call"])
    def test_binding_all_identity_and_policy_dimensions(self):
        row=SimpleNamespace(name="private",revision=1,agent="agent",sender="+12025550101")
        doc=SimpleNamespace(name="account",phone_id="111",business_id="222")
        initial=m.binding(row,doc,1)
        for target,key,new in ((row,"revision",2),(row,"agent","other"),(row,"sender","+12025550102"),
            (doc,"name","other"),(doc,"phone_id","333"),(doc,"business_id","444")):
            old=getattr(target,key);setattr(target,key,new)
            self.assertNotEqual(initial,m.binding(row,doc,1))
            setattr(target,key,old)
        self.assertNotEqual(initial,m.binding(row,doc,2))
        self.assertNotIn(row.sender,initial)
    def test_provider_error_is_redacted(self):
        account=SimpleNamespace(phone_id="111")
        with patch("onechat.whatsapp.accounts.graph",side_effect=RuntimeError("PRIVATE")) as graph:
            self.assertEqual(m.provider_check(account,"12025550101"),m.unavailable("provider_error"))
            graph.assert_called_once_with(account,"111/call_permissions",params={"user_wa_id":"12025550101"},method="GET")
    def test_epoch_changes_snapshot_key(self):
        row=SimpleNamespace(name="private",revision=1,agent="agent",sender="+12025550101")
        doc=SimpleNamespace(name="account",phone_id="111",business_id="222")
        value=(row,doc,"12025550101",{},1)
        with patch.object(m,"epoch",side_effect=["a","b"]):
            self.assertNotEqual(m.observed_key(value),m.observed_key(value))
    def test_blocked_always_preserves_browser_routing(self):
        for reason in ("ownership_required","consent_required","outbound_disabled","provider_error","permission_changed"):
            row=m.blocked(reason)
            self.assertEqual(row["effective_mode"],"system_only")
            self.assertFalse(row["bridge_ready"])
            self.assertFalse(row["activation_available"])
            self.assertIsNone(row["permission"])
    def test_effective_mode_requires_all_live_prerequisites(self):
        local={"schema":True,"account_approved":True,"workers_ready":True,
            "runtime_configured":True,"media_capability":True,"bridge_ready":True,
            "whatsapp_only_ready":True,"manual_move_ready":True}
        permission={"can_call":True}
        for mode in ("parallel","system_first","whatsapp_only","system_only"):
            result=m.effective_readiness(mode,permission,local)
            self.assertEqual(result["effective_mode"],mode)
        self.assertEqual(m.effective_readiness("parallel",None,local)["effective_mode"],"system_only")
        for key in ("schema","account_approved","workers_ready","runtime_configured","media_capability"):
            result=m.effective_readiness("parallel",permission,{**local,key:False,"bridge_ready":False})
            self.assertEqual(result["effective_mode"],"system_only")
            self.assertFalse(result["manual_move_ready"])
        self.assertEqual(m.effective_readiness("whatsapp_only",permission,{**local,"whatsapp_only_ready":False})["effective_mode"],"system_only")
        self.assertFalse(m.effective_readiness("parallel",{"can_call":"true"},local)["activation_available"])
if __name__=="__main__":unittest.main()
