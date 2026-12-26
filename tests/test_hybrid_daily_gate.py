import unittest
from datetime import date, datetime, timezone
from src.research_simplified.hybrid_daily_gate import target_utc, plan, preview_bytes

class DailyGate(unittest.TestCase):
    def test_dst(self):
        self.assertEqual(target_utc(date(2026,12,27)).isoformat(),"2026-12-26T22:00:00+00:00")
        self.assertEqual(target_utc(date(2026,7,27)).isoformat(),"2026-07-26T23:00:00+00:00")
    def test_dst_boundaries(self):
        self.assertEqual(target_utc(date(2026,4,4)).hour,22)
        self.assertEqual(target_utc(date(2026,4,5)).hour,23)
        self.assertEqual(target_utc(date(2026,10,3)).hour,23)
        self.assertEqual(target_utc(date(2026,10,4)).hour,22)
    def test_early_due_late(self):
        for stamp,expected in [
            ("2026-12-26T21:59:59+00:00","EARLY_DO_NOT_RUN"),
            ("2026-12-26T22:00:00+00:00","DUE_CANONICAL_STATE_UNKNOWN"),
            ("2026-12-27T00:00:00+00:00","MISSED_WINDOW_DO_NOT_BACKDATE")]:
            self.assertEqual(plan(datetime.fromisoformat(stamp))["state"],expected)
    def test_canonical_guard(self):
        now=datetime.fromisoformat("2026-12-26T22:10:00+00:00")
        self.assertEqual(plan(now,last_verified_report_day=date(2026,12,27),state_verified=True)["state"],
                         "ALREADY_REPORTED_DO_NOT_DUPLICATE")
        self.assertEqual(plan(now,last_verified_report_day=date(2026,12,24),state_verified=True)["prior_unreported_calendar_days"],2)
        with self.assertRaises(ValueError):plan(now,last_verified_report_day=date(2026,12,27))
        with self.assertRaises(ValueError):plan(now,last_verified_report_day=date(2026,12,28),state_verified=True)
    def test_whitelist(self):
        raw=plan(datetime.fromisoformat("2026-12-26T22:10:00+00:00"))
        self.assertIn(b"NOT_RUN",preview_bytes(raw))
        for change in [{"symbol":"SYNTHETIC"}, {"market_candidate_count":0},
                       {"blockers":["arbitrary text"]}, {"actual_market_run":"DONE"},
                       {"state":"html<script>"}, {"prior_unreported_calendar_days":0}]:
            with self.assertRaises(ValueError):preview_bytes(raw|change)
    def test_shared_mac_cloud_gate(self):
        from src.research_simplified.hybrid_run import scheduled_check
        now=datetime.fromisoformat('2026-12-26T22:10:00+00:00')
        receipt=scheduled_check(now=now)
        self.assertEqual(receipt['state'],plan(now)['state'])
        self.assertTrue(receipt['in_target_window'])
        self.assertEqual(receipt['requests'],0)
    def test_naive(self):
        with self.assertRaises(ValueError):plan(datetime(2026,12,27,8,30))

if __name__=="__main__":unittest.main()
