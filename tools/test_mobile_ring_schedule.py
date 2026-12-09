import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling.mobile_ring_schedule import Schedule
from onechat.calling.mobile_race import RaceState

class RingScheduleTests(unittest.TestCase):
    def setUp(self):self.state=RaceState.begin("a"*32,"b"*32,"c"*32,100,145)
    def test_parallel_both_immediate(self):
        schedule=Schedule.plan("parallel",100,145)
        self.assertTrue(schedule.browser_allowed(self.state,100))
        self.assertTrue(schedule.mobile_allowed(self.state,100))
    def test_system_first_exact_due(self):
        schedule=Schedule.plan("system_first",100,145,15)
        self.assertTrue(schedule.browser_allowed(self.state,100))
        self.assertFalse(schedule.mobile_allowed(self.state,114))
        self.assertTrue(schedule.mobile_allowed(self.state,115))
    def test_browser_decline_advances_fallback(self):
        schedule=Schedule.plan("system_first",100,145,30)
        declined,_=self.state.decline("system",self.state.system,101,authenticated=True)
        self.assertFalse(schedule.browser_allowed(declined,102))
        self.assertTrue(schedule.mobile_allowed(declined,102))
    def test_winner_disables_both_offers(self):
        schedule=Schedule.plan("parallel",100,145)
        chosen,_=self.state.select("system",self.state.system,102,authenticated=True,media_ready=True,authorized=True)
        self.assertFalse(schedule.mobile_allowed(chosen,103))
        self.assertFalse(schedule.browser_allowed(chosen,103))
    def test_whatsapp_only_fallback_explicit(self):
        strict=Schedule.plan("whatsapp_only",100,145,system_fallback=False)
        fallback=Schedule.plan("whatsapp_only",100,145,system_fallback=True)
        self.assertFalse(strict.browser_allowed(self.state,101,mobile_failed=True))
        self.assertFalse(fallback.browser_allowed(self.state,101))
        self.assertTrue(fallback.browser_allowed(self.state,101,mobile_failed=True))
        self.assertTrue(strict.mobile_allowed(self.state,101))
    def test_hard_deadline_and_minimum_handset_window(self):
        schedule=Schedule.plan("parallel",100,145)
        self.assertTrue(schedule.mobile_allowed(self.state,140))
        self.assertFalse(schedule.mobile_allowed(self.state,141))
        self.assertFalse(schedule.browser_allowed(self.state,145))
        self.assertFalse(schedule.mobile_allowed(self.state,99))
    def test_invalid_windows(self):
        for args in (("unknown",100,145),("parallel",100,146),("system_first",100,104),("system_first",100,145,31)):
            with self.assertRaises(ValueError):Schedule.plan(*args)
if __name__=="__main__":unittest.main()
