import sys,pathlib,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling.call_switch_policy import Workspace,Leg,Phase,SwitchError,MAX_WINDOW

A=Leg("internal-a","Internal")
B=Leg("whatsapp-b","WhatsApp")
C=Leg("internal-c","Internal")
def begin():
    return Workspace(A).begin(B,"op",0,100,120,authorized=True,owns_device=True)[0]
def connecting():
    return begin().held("op",1,101,confirmed=True,owned=True)[0]
def ready():
    return connecting().connected("op",2,102,media_ready=True,authorized=True,original_held=True)[0]

class TestSwitch(unittest.TestCase):
    def test_begin_is_muted_and_bounded(self):
        w,e=Workspace(A).begin(B,"op",0,100,1000,authorized=True,owns_device=True)
        self.assertIsNone(w.audible);self.assertEqual(w.until,100+MAX_WINDOW)
        self.assertEqual(w.phase,Phase.HOLDING);self.assertEqual(e,(("pause",A),))
        self.assertEqual(begin().until,120)

    def test_admission_needs_authorization_and_exact_device_revision(self):
        w=Workspace(A)
        for auth,owned,rev in [(False,True,0),(True,False,0),(True,True,1),(1,True,0),(True,True,True)]:
            self.assertEqual(w.begin(B,"op",rev,100,120,authorized=auth,owns_device=owned),(w,()))
        self.assertEqual(w.begin(B,"op",0,120,120,authorized=True,owns_device=True),(w,()))
        with self.assertRaises(SwitchError):w.begin(A,"op",0,100,120,authorized=True,owns_device=True)
        with self.assertRaises(SwitchError):Leg("x","Other")
        with self.assertRaises(SwitchError):Leg("x/y","Internal")

    def test_hold_before_connect(self):
        w=begin()
        for op,rev,t,confirmed,owned in [("op",0,101,True,True),("other",1,101,True,True),("op",1,120,True,True),("op",1,101,False,True),("op",1,101,True,False)]:
            self.assertEqual(w.held(op,rev,t,confirmed=confirmed,owned=owned),(w,()))
        nxt,e=w.held("op",1,101,confirmed=True,owned=True)
        self.assertEqual(e,(("connect_muted",B),));self.assertIsNone(nxt.audible)
        self.assertEqual(nxt.held("op",1,101,confirmed=True,owned=True),(nxt,()))

    def test_media_ready_not_answer_or_permission_alone(self):
        w=connecting()
        for media,auth,held in [(False,True,True),(True,False,True),(True,True,False)]:
            self.assertEqual(w.connected("op",2,102,media_ready=media,authorized=auth,original_held=held),(w,()))
        nxt,e=w.connected("op",2,102,media_ready=True,authorized=True,original_held=True)
        self.assertEqual(nxt.audible,B);self.assertEqual(nxt.background,A);self.assertEqual(e,(("activate",B),))

    def test_cannot_admit_third_leg(self):
        w=ready()
        self.assertEqual(w.begin(C,"op2",3,110,140,authorized=True,owns_device=True),(w,()))

    def test_failed_connection_restores_original_only_after_confirmation(self):
        w=connecting()
        self.assertEqual(w.abort("op",2,103,owned=False),(w,()))
        restore,e=w.abort("op",2,103,owned=True)
        self.assertEqual(e,(("cancel_candidate",B),("restore",A)));self.assertIsNone(restore.audible)
        self.assertEqual(restore.restored("op",3,104,media_ready=True,other_safe=False),(restore,()))
        self.assertEqual(restore.restored("op",3,104,media_ready=True,other_safe=True,keep_background=True),(restore,()))
        done,e=restore.restored("op",3,104,media_ready=True,other_safe=True)
        self.assertEqual(done.phase,Phase.IDLE);self.assertEqual(done.audible,A);self.assertIsNone(done.background)
        self.assertEqual(e,(("activate",A),))

    def test_deadline_blocks_late_ack_and_expires_once(self):
        w=connecting()
        self.assertEqual(w.expire(119),(w,()))
        self.assertEqual(w.connected("op",2,120,media_ready=True,authorized=True,original_held=True),(w,()))
        restore,e=w.expire(120);self.assertEqual(restore.phase,Phase.RESTORING)
        self.assertEqual(restore.expire(121),(restore,()))
        self.assertEqual(restore.connected("op",2,121,media_ready=True,authorized=True,original_held=True),(restore,()))

    def test_swap_requires_both_legs_and_no_early_audio(self):
        w=ready()
        self.assertEqual(w.swap("op2",3,110,authorized=False,owns_device=True),(w,()))
        sw,e=w.swap("op2",3,110,authorized=True,owns_device=True)
        self.assertIsNone(sw.audible);self.assertEqual(e,(("pause",B),))
        self.assertEqual(sw.swapped("op2",4,111,previous_held=False,target_ready=True,authorized=True),(sw,()))
        done,e=sw.swapped("op2",4,111,previous_held=True,target_ready=True,authorized=True)
        self.assertEqual(done.audible,A);self.assertEqual(done.background,B);self.assertEqual(e,(("activate",A),))
        self.assertEqual(done.swapped("op2",4,111,previous_held=True,target_ready=True,authorized=True),(done,()))

    def test_swap_timeout_preserves_both_calls(self):
        w=ready().swap("op2",3,110,authorized=True,owns_device=True)[0]
        r,e=w.expire(155)
        self.assertEqual(e,(("hold",A),("restore",B)));self.assertTrue(r.restore_pair);self.assertIsNone(r.audible)
        self.assertEqual(r.restored("op2",5,156,media_ready=True,other_safe=True),(r,()))
        done,e=r.restored("op2",5,156,media_ready=True,other_safe=True,keep_background=True)
        self.assertEqual(done.audible,B);self.assertEqual(done.background,A)

    def test_invalid_workspace_shape(self):
        for params in [{"background":A},{"revision":True},{"phase":Phase.READY},{"phase":Phase.RESTORING,"background":B,"operation":"x","until":0}]:
            with self.assertRaises(SwitchError):Workspace(A,**params)

if __name__=="__main__":unittest.main()
