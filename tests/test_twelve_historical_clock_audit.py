import unittest
from src.collectors.twelve_historical_clock_audit import classify_pair,clock_hypotheses,cross_page_diagnostic

class HistoricalTwelveClock(unittest.TestCase):
    def test_two_hypotheses_do_not_become_authority(self):
        x=clock_hypotheses("2020-01-30T04:00:00+00:00","2021-12-31T19:00:00+00:00")
        self.assertEqual(len(x["Sydney_offset_transitions"]),4)
        self.assertEqual(len(x["New_York_offset_transitions"]),4)
        self.assertNotEqual(x["candidate_models"]["FRIDAY_FIXED_EST"]["candidate_overlapped_hours"],x["candidate_models"]["FRIDAY_NEW_YORK_CIVIL"]["candidate_overlapped_hours"])
        self.assertFalse(x["calendar_authority"])
        self.assertFalse(x["formal_OHLC"])
    def test_odd_weekend_not_dst(self):
        x=classify_pair("2020-02-07T20:00:00+00:00","2020-02-09T20:00:00+00:00","4h")
        self.assertEqual(x["remainder_seconds"],0)
        self.assertEqual(x["Sydney_offset_transitions"],[])
        self.assertEqual(x["disposition"],"UNKNOWN_NOT_HOLIDAY_OR_DST_PROOF")
    def test_sydney_shift_not_calendar_proof(self):
        x=classify_pair("2020-04-04T12:00:00+00:00","2020-04-04T21:00:00+00:00","4h")
        self.assertEqual(x["remainder_seconds"],3600)
        self.assertEqual(len(x["Sydney_offset_transitions"]),1)
        self.assertFalse(x["formal_OHLC"])
    def test_non_utc_and_reordered_rejected(self):
        with self.assertRaises(ValueError):classify_pair("2020-04-04 12:00:00","2020-04-04T21:00:00+00:00","4h")
        with self.assertRaises(ValueError):classify_pair("2020-04-04T21:00:00+00:00","2020-04-04T12:00:00+00:00","4h")
    def test_cross_page_detects_hidden_irregularity(self):
        p=dict(symbol="EUR/USD",interval="4h",status="BOUNDED_GEOMETRY_QA_ONLY",accepted_rows=2,
               planned_start="2020-04-03 00:00:00",planned_end="2020-04-04 12:00:00",
               first="2020-04-03 00:00:00+00:00",last="2020-04-04 12:00:00+00:00")
        q=dict(p,planned_start="2020-04-04 12:00:01",planned_end="2020-04-06 01:00:00",
               first="2020-04-04 21:00:00+00:00",last="2020-04-06 01:00:00+00:00")
        x=cross_page_diagnostic([q,p],"EUR/USD","4h")
        self.assertEqual(x["cross_page_irregular_grid_pairs"],1);self.assertFalse(x["exact_missing_labels_available"])
        with self.assertRaises(ValueError):cross_page_diagnostic([p,dict(q,planned_start=p["planned_end"])],"EUR/USD","4h")
    def test_daily_requested_tail_and_internal_difference(self):
        p=dict(symbol="EUR/USD",interval="1day",status="BOUNDED_GEOMETRY_QA_ONLY",accepted_rows=2,
             planned_start="2021-12-27",planned_end="2021-12-30",first="2021-12-27",last="2021-12-29")
        x=cross_page_diagnostic([p],"EUR/USD","1day")
        self.assertEqual(x["weekday_count_requested_NOT_CALENDAR"],4)
        self.assertEqual(x["observed_span_weekday_discrepancy_NOT_MISSING_PROOF"],1)
        self.assertFalse(x["formal_OHLC"])
    def test_rejected_page_no_rows(self):
        p=dict(symbol="USD/JPY",interval="1day",status="REJECTED_QA",accepted_rows=0,
            planned_start="2021-12-27",planned_end="2021-12-30")
        self.assertEqual(cross_page_diagnostic([p],"USD/JPY","1day")["accepted_rows"],0)
