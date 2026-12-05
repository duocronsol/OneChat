import sys,pathlib,unittest
from dataclasses import replace
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling.mobile_endpoint_policy import Policy,Eligibility,resolve,incoming_plan,manual_handoff_allowed
from onechat.calling.mobile_leg_policy import Race,Handoff

READY=Eligibility(True,True,True,True,True,True)
BASE=Policy(enabled=True,default="parallel",allow_override=True,allow_manual=True)

class MobilePolicyTest(unittest.TestCase):
    def plan(self,p=BASE,profile="inherit",e=READY,**kw):
        return incoming_plan(p,profile,e,context="customer",**kw)
    def test_disabled_defaults_to_system(self):
        self.assertEqual(self.plan(Policy(), "parallel").initial,("system",))
    def test_enforced_admin_mode(self):
        self.assertEqual(resolve(replace(BASE,allow_override=False),"whatsapp_only"),"parallel")
    def test_agent_override(self):
        self.assertEqual(self.plan(profile="whatsapp_only").initial,("whatsapp",))
        self.assertEqual(self.plan(profile="system_only").initial,("system",))
    def test_parallel_and_delayed(self):
        self.assertEqual(self.plan().initial,("system","whatsapp"))
        plan=self.plan(profile="system_first")
        self.assertEqual((plan.initial,plan.delayed,plan.delay),(("system",),("whatsapp",),15))
    def test_each_mobile_gate_required(self):
        for field in ("verified","consent","provider_permission","account_eligible","bridge_ready","context_approved"):
            plan=self.plan(e=replace(READY,**{field:False}))
            self.assertEqual(plan.initial,("system",))
            self.assertEqual(plan.reason,"mobile_unavailable")
    def test_strict_mobile_only_fallback(self):
        self.assertEqual(self.plan(replace(BASE,allow_system_fallback=False),"whatsapp_only",Eligibility()).initial,())
        self.assertEqual(self.plan(BASE,"whatsapp_only",Eligibility()).initial,("system",))
    def test_emergency_and_agent_gate(self):
        self.assertFalse(self.plan(e=replace(READY,emergency_stop=True)).initial)
        self.assertFalse(self.plan(eligible_agent=False).initial)
    def test_manual_requires_current_owner_and_media(self):
        for context in ("customer","internal","conference"):
            self.assertTrue(manual_handoff_allowed(BASE,READY,context=context,active=True,owns_leg=True))
            self.assertFalse(manual_handoff_allowed(BASE,READY,context=context,active=True,owns_leg=False))
            self.assertFalse(manual_handoff_allowed(BASE,Eligibility(),context=context,active=True,owns_leg=True))
        self.assertFalse(manual_handoff_allowed(replace(BASE,allow_manual=False),READY,context="customer",active=True,owns_leg=True))
    def test_invalid_modes_and_timeout(self):
        for seconds in (0,31,True):
            with self.assertRaises(ValueError):Policy(fallback_seconds=seconds)
        with self.assertRaises(ValueError):resolve(BASE,"invalid")
        with self.assertRaises(ValueError):incoming_plan(BASE,"inherit",READY,context="unknown")

class LegPolicyTest(unittest.TestCase):
    def test_first_ready_endpoint_wins(self):
        race=Race(("system","whatsapp"))
        for winner,loser in (("system","whatsapp"),("whatsapp","system")):
            state,ok,cancel=race.claim(winner,authenticated=True,media_ready=True)
            self.assertTrue(ok);self.assertEqual(cancel,(loser,))
            self.assertEqual(state.claim(loser,authenticated=True,media_ready=True),(state,False,()))
            self.assertEqual(state.claim(winner,authenticated=True,media_ready=True),(state,True,()))
    def test_answer_not_media_ready(self):
        race=Race(("system","whatsapp"))
        self.assertEqual(race.claim("whatsapp",authenticated=True,media_ready=False),(race,False,()))
        self.assertEqual(race.claim("system",authenticated=False,media_ready=True),(race,False,()))
    def test_close_blocks_late_answer(self):
        state,stop=Race(("system","whatsapp")).close()
        self.assertEqual(stop,("system","whatsapp"))
        self.assertEqual(state.claim("whatsapp",authenticated=True,media_ready=True),(state,False,()))
        self.assertEqual(state.close(),(state,()))
    def test_handoff_make_before_break(self):
        h=Handoff("system","whatsapp")
        self.assertEqual(h.active_endpoint,"system")
        self.assertEqual(h.commit(authenticated=True,media_ready=False,authorized=True),(h,()))
        self.assertEqual(h.commit(authenticated=True,media_ready=True,authorized=False),(h,()))
        committed,release=h.commit(authenticated=True,media_ready=True,authorized=True)
        self.assertEqual(committed.active_endpoint,"whatsapp")
        self.assertEqual(release,("system",))
        self.assertEqual(committed.abort(),(committed,()))
    def test_failed_handoff_restores_original(self):
        h=Handoff("system","whatsapp")
        aborted,release=h.abort()
        self.assertEqual(aborted.active_endpoint,"system")
        self.assertEqual(release,("whatsapp",))
        self.assertEqual(aborted.commit(authenticated=True,media_ready=True,authorized=True),(aborted,()))
if __name__=="__main__":unittest.main()
