"""Pure state/journal contract qualification. No media or provider traffic."""
import pathlib,sys,unittest,json
from dataclasses import replace
from types import SimpleNamespace
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import mobile_race as r,mobile_race_store as store
E="a"*32; A="b"*32; B="c"*32
def begin():return r.RaceState.begin(E,A,B,100,140)
def select(s,endpoint="system",candidate=A,now=101,**kw):
    return s.select(endpoint,candidate,now,**dict(dict(authenticated=True,media_ready=True,authorized=True),**kw))
class RaceTests(unittest.TestCase):
    def test_bounded_identity_and_deadline(self):
        for args in ((E,A,A,100,140),(E,A,B,100,146),(E,A,B,100,100),("x",A,B,100,140),(E,A,B,True,140)):
            with self.assertRaises(ValueError):r.RaceState.begin(*args)
    def test_first_ready_selects_but_does_not_activate(self):
        for endpoint,candidate,loser in (("system",A,"whatsapp"),("whatsapp",B,"system")):
            state,ops=select(begin(),endpoint,candidate)
            self.assertEqual(state.phase,"selected")
            self.assertEqual(state.active,"")
            self.assertEqual(ops,(("isolate",loser),("activate",endpoint)))
            self.assertEqual(select(state,loser,B if loser=="whatsapp" else A),(state,()))
    def test_untrusted_or_unready_proof_and_expired_selection(self):
        state=begin()
        for field in ("authenticated","media_ready","authorized"):
            self.assertEqual(select(state,**{field:False}),(state,()))
            self.assertEqual(select(state,**{field:1}),(state,()))
        self.assertEqual(select(state,candidate=B),(state,()))
        self.assertEqual(select(state,now=140),(state,()))
    def test_decline_is_not_global_and_late_ready_denied(self):
        state,_=begin().decline("system",A,101,authenticated=True)
        self.assertEqual(state.phase,"offering")
        self.assertEqual(select(state),(state,()))
        self.assertEqual(select(state,"whatsapp",B)[0].selected,"whatsapp")
        closed,ops=state.decline("whatsapp",B,102,authenticated=True)
        self.assertEqual(closed.phase,"closing")
        self.assertEqual(ops,(("close","system"),("close","whatsapp")))
    def test_activation_requires_selected_exact_endpoint_and_authorization(self):
        state,_=select(begin())
        for endpoint,now,auth in (("whatsapp",102,True),("system",140,True),("system",102,False)):
            self.assertEqual(state.confirmed("activate",endpoint,now,authorized=auth),state)
        active=state.confirmed("activate","system",102,authorized=True)
        self.assertEqual(active.active,"system")
        self.assertEqual(active.expire(141),(active,()))
    def test_expire_supersedes_pending_activation(self):
        state,_=select(begin())
        closed,ops=state.expire(140)
        self.assertEqual(closed.revision,state.revision+1)
        self.assertEqual(closed.phase,"closing")
        self.assertEqual(closed.active,"")
        self.assertEqual(closed.confirmed("activate","system",141,authorized=True),closed)
        self.assertEqual(closed.confirmed("finish_close","whatsapp",141,authorized=False).phase,"closed")
    def test_invalid_state_shapes(self):
        state=begin()
        for change in ({"active":"system"},{"phase":"active"},{"selected":"system"},{"declined":("system","system")},{"revision":True}):
            with self.assertRaises(ValueError):replace(state,**change)
    def test_state_roundtrip_and_strict_shape(self):
        state,_=select(begin())
        self.assertEqual(store.decode(store.encode(state)),state)
        for raw in ("[]","{}","x"*4097,'{"epoch":1}'):
            with self.assertRaises(ValueError):store.decode(raw)
    def test_journal_order_and_exact_effect_identity(self):
        state,_=select(begin())
        rows=store.expected_effects(state)
        def pending(data):return store.pending(SimpleNamespace(effects_json=json.dumps(data)),state)
        self.assertEqual(pending(rows),rows)
        self.assertEqual(pending(rows[1:]),rows[1:])
        for bad in ([],rows[:1],list(reversed(rows)),[{**rows[0],"candidate":B if rows[0]["candidate"]==A else A},rows[1]], [{**rows[1],"id":"wrong"}]):
            with self.assertRaises(ValueError):pending(bad)
    def test_close_effect_identity_changes_revision(self):
        state,_=select(begin())
        close,_=state.close()
        self.assertFalse({e["id"] for e in store.expected_effects(state)} & {e["id"] for e in store.expected_effects(close)})
if __name__=="__main__":unittest.main()
