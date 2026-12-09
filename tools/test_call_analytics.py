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
if __name__=="__main__":unittest.main()
