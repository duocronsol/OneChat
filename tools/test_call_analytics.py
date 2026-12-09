import pathlib,sys,unittest
from datetime import datetime
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from onechat.calling import analytics as a
class AnalyticsTest(unittest.TestCase):
    def test_aggregate_only_visible_and_known_durations(self):
        rows=[dict(status="Completed",direction="Inbound",started_at="2026-12-01 12:00:00",first_agent_at="2026-12-01 12:00:10",ended_at="2026-12-01 12:01:10",duration_seconds=60),
            dict(status="Missed",direction="Internal",started_at="2026-12-01 13:00:00",first_agent_at=None,ended_at="2026-12-01 13:00:10",duration_seconds=None),
            dict(status="Completed",direction="Outbound",started_at="2026-12-02 12:00:00",first_agent_at="2026-12-02 12:00:20",ended_at="2026-12-02 12:02:20",duration_seconds=120)]
        result=a.aggregate(rows)
        self.assertEqual(result["total"],3)
        self.assertEqual(result["answer_rate"],66.7)
        self.assertEqual(result["average_wait_seconds"],10)
        self.assertEqual(result["average_duration_seconds"],90)
        self.assertEqual(result["daily"][0],dict(day="2026-12-01",total=2,connected=1,missed=1))
        self.assertEqual(result["statuses"],{"Completed":2,"Missed":1})
    def test_no_sample_means_unknown_not_zero(self):
        result=a.aggregate([])
        self.assertIsNone(result["answer_rate"]);self.assertIsNone(result["average_duration_seconds"])
    def test_nonparticipant_never_reads_thread(self):
        from types import SimpleNamespace as Row
        self.assertFalse(a.internal_visible(Row(caller="a",callee="b",thread="private"),"c"))
    def test_summary_is_explicitly_bounded_and_guarded(self):
        from types import SimpleNamespace as Row
        with patch.object(a.history,"guard") as guard,patch.object(a,"now_datetime",return_value=datetime(2026,12,9)),patch.object(a,"external_rows",return_value=[]) as ext,patch.object(a,"internal_rows",return_value=[]) as intr,patch.object(a.frappe,"session",Row(user="agent")):
            result=a.summary(7)
            guard.assert_called_once();self.assertEqual(ext.call_count,2);intr.assert_called_once()
            self.assertEqual(result["limit_per_transport"],500)
    def test_period_cursor_is_opaque_scoped_and_progresses_across_transports(self):
        from types import SimpleNamespace as Row
        from unittest.mock import Mock
        from datetime import timedelta
        data={}
        cache=Row(get_value=lambda key,**kwargs:data.get(key),set_value=lambda key,value,**kwargs:data.update({key:value}))
        actor=Row(user="agent")
        with patch.object(a.history,"guard"),patch.object(a.frappe,"session",actor),patch.object(a.frappe,"cache",return_value=cache),patch.object(a,"now_datetime",return_value=datetime(2026,12,9)),patch.object(a,"scan_rows",side_effect=[([],True,"hidden-key"),([],False,"end"),([],False,None),([],False,None)]) as scan:
            first=a.period_page(7)
            self.assertNotIn("hidden-key",str(first));self.assertEqual(first["direction"],"Inbound")
            token=first["continuation"]
            self.assertEqual(len(token),64)
            actor.user="other"
            with patch.object(a.frappe,"throw",side_effect=PermissionError):
                with self.assertRaises(PermissionError):a.period_page(7,token)
                actor.user="agent"
                with self.assertRaises(PermissionError):a.period_page(30,token)
            second=a.period_page(7,token)
            self.assertEqual(scan.call_args.args[3],"hidden-key")
            third=a.period_page(7,second["continuation"])
            fourth=a.period_page(7,third["continuation"])
            self.assertEqual((second["direction"],third["direction"],fourth["direction"]),("Inbound","Outbound","Internal"))
            self.assertIsNone(fourth["continuation"])
    def test_exact_sample_counts_for_weighted_merge(self):
        rows=[dict(direction="Inbound",status="Completed",started_at="2026-12-01 12:00:00",first_agent_at="2026-12-01 12:00:10",ended_at="2026-12-01 12:01:10",duration_seconds=70),
              dict(direction="Outbound",status="Completed",started_at="2026-12-01 12:00:00",first_agent_at="2026-12-01 12:00:20",ended_at="2026-12-01 12:01:20",duration_seconds=60)]
        samples=a.scan_aggregate(rows)["samples"]
        self.assertEqual(samples,dict(wait_sum=10,wait_count=1,duration_sum=130,duration_count=2,after_sum=120,after_count=2))
if __name__=="__main__":unittest.main()
