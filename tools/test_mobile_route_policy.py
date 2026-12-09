import pathlib,sys,unittest
from types import SimpleNamespace as Row
from unittest.mock import patch,Mock
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import mobile_route_policy as p
from onechat.collaboration import communication_policy as policy,endpoint_registry as endpoints

class StrictTests(unittest.TestCase):
    def row(self):
        return Row(name="parent",account="a",queue_user="agent",status="Queued",prepared=1,provider_accepted=1,queue_since="2026-01-01 12:00:00",answer_deadline="2026-01-01 12:00:30",mobile_fallback_key=None)
    def test_default_off(self):
        with patch.object(p.frappe,"conf",{}):
            self.assertTrue(p.legacy_allowed(self.row()))
    def test_strict_fallback_is_exact_and_optional(self):
        row=self.row()
        prefs={**policy.DEFAULT,"handoff_requested":True,"default_mode":"whatsapp_only"}
        endpoint=Row(call_preference="inherit",revision=3)
        with patch.object(p,"enabled",return_value=True),patch.object(policy,"read",return_value=(prefs,7)),patch.object(p.frappe,"db",Row(table_exists=lambda x:True,get_value=lambda *a,**k:endpoint)):
            self.assertFalse(p.legacy_allowed(row))
            decision=p.strict(row);row.mobile_fallback_key=decision[0]
            self.assertTrue(p.legacy_allowed(row))
            for field,value in (("queue_user","other"),("account","b"),("queue_since","later"),("answer_deadline","later")):
                previous=getattr(row,field);setattr(row,field,value);self.assertFalse(p.legacy_allowed(row));setattr(row,field,previous)
            endpoint.revision=4;self.assertFalse(p.legacy_allowed(row));endpoint.revision=3
            prefs["allow_system_fallback"]=False
            self.assertFalse(p.legacy_allowed(row))
    def test_only_direct_prepared_offer(self):
        row=self.row();row.queue_user=None
        with patch.object(p,"enabled",return_value=True):
            self.assertTrue(p.legacy_allowed(row))
    def test_no_grant_when_disabled_by_policy(self):
        with patch.object(p.frappe,"db",Mock()) as db:
            self.assertFalse(p.grant_fallback("x","a",("key",False)))
            db.rollback.assert_not_called()
if __name__=="__main__":unittest.main()
