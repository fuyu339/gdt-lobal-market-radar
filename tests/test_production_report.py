"""Production report persistence, synthetic lifecycle; zero-data report is real blocked output."""
import csv,json,tempfile,unittest
from pathlib import Path
from src.production.__main__ import create_report
from src.production.reporting import archive_report
from src.production.lifecycle import make_event,advance_event,compare_reports,revise_event

def event(status="WAIT_ENTRY",ttl=3):
    return make_event(instrument="SYNTHETIC",timeframe="D1",zone_id="zone1",strategy="PA",
                      direction="long",signal_time="2026-01-01T00:00:00Z",frozen={"stop":90,"target":120,"entry":100,"entry_style":"breakout","zone":[98,99]},status=status,ttl=ttl)
def bar(day,high=99,low=95,closed=True,**kw):
    return {"bar_end":f"2026-01-{day:02}T00:00:00Z","is_closed":closed,"open":(high+low)/2,"close":(high+low)/2,"high":high,"low":low,**kw}
class ProductionReportTests(unittest.TestCase):
    def test_12_target_before_entry_missed(self):
        # limit above? entry limit=100, bar range 110..121 target touched and entry not touched
        e=event();e["frozen"]["entry_style"]="limit"
        x=advance_event(e,[bar(2,121,110)])
        self.assertEqual(x["status"],"MISSED");self.assertIsNone(x["actual_pnl"])
    def test_13_same_bar_unknown(self):
        x=advance_event(event(),[bar(2,102,89)])
        self.assertEqual(x["status"],"PATH_UNKNOWN")
    def test_verified_entry_first_technical_target_and_stop(self):
        verified={"verified_entry_path":True,"quote_verified":True,"verified_sequence":"ENTRY_FIRST"}
        self.assertEqual(advance_event(event(),[bar(2,121,95,**verified)])["status"],"COMPLETED")
        self.assertEqual(advance_event(event(),[bar(2,102,89,**verified)])["status"],"INVALID")
        self.assertEqual(advance_event(event(),[bar(2,121,89,**verified)])["status"],"PATH_UNKNOWN")
        self.assertEqual(advance_event(event(),[bar(2,121,95,verified_entry_path=True,verified_sequence="ENTRY_FIRST")])["status"],"PATH_UNKNOWN")
        x=advance_event(event(),[bar(2,121,95,**verified)])
        self.assertIsNone(x["actual_fill"]);self.assertIsNone(x["actual_pnl"])
    def test_confirmed_six_bar_tracking_final_boundary_then_expiry(self):
        # Even with a long underlying setup TTL, the sixth complete bar is
        # the final confirmed tracking bar. A target on it beats expiry.
        e=event("ELIGIBLE",ttl=12)
        x=advance_event(e,[bar(d) for d in range(2,8)])
        self.assertEqual((x["status"],x["confirmed_age"]),("EXPIRED",6))
        self.assertEqual(advance_event(x,[bar(8,121,99)])["status"],"EXPIRED")
        y=advance_event(e,[bar(d) for d in range(2,7)]+[bar(7,121,99)])
        self.assertEqual((y["status"],y["confirmed_age"]),("COMPLETED",6))
        # Restore an old persisted state from before correction.
        e["confirmed_age"]=6
        self.assertEqual(advance_event(e,[bar(2,121,99)])["status"],"EXPIRED")
    def test_sixth_bar_history_only_freshness_and_terminal_recovery(self):
        e=event("ELIGIBLE",ttl=12)
        prefix=[bar(d) for d in range(2,7)]
        self.assertNotIn("history_freshness",advance_event(e,prefix)["history"][-1])
        for high,low,expected in ((99,95,"EXPIRED"),(121,99,"COMPLETED"),
                                  (99,89,"INVALID"),(121,89,"PATH_UNKNOWN")):
            with self.subTest(expected=expected):
                x=advance_event(e,prefix+[bar(7,high,low)])
                self.assertEqual(x["status"],expected)
                self.assertEqual(x["history"][-1]["history_freshness"],1)
                later=[bar(7,122,88),bar(8,122,88,resolve_previous_path=True)]
                self.assertEqual(advance_event(x,later),x)
                self.assertEqual(advance_event(e,prefix+[bar(7,high,low)]+later),x)
        # Closed-session gaps/duplicate/unclosed bars consume no extra bar.
        missing=advance_event(e,prefix+[bar(7,closed=False)])
        self.assertEqual(missing["confirmed_age"],5)
        self.assertNotIn("history_freshness",missing["history"][-1])
        # Invalid expected sixth cannot establish expiry or freshness.
        invalid=advance_event(e,prefix+[{**bar(7),"high":None}])
        self.assertEqual(invalid["status"],"UNKNOWN")
        self.assertNotIn("history_freshness",invalid["history"][-1])

    def test_14_wait_confirm_without_evidence(self):
        self.assertEqual(advance_event(event("WAIT_CONFIRM"),[bar(2)])["status"],"WAIT_CONFIRM")
    def test_15_wait_retest(self):
        self.assertEqual(advance_event(event("WAIT_RETEST"),[bar(2)])["status"],"WAIT_RETEST")
    def test_23_closed_or_duplicate_dont_age(self):
        e=event()
        x=advance_event(e,[bar(1),bar(2,closed=False),bar(3),bar(3)])
        self.assertEqual(x["age"],1)
        self.assertEqual(x["status"],"WAIT_ENTRY")
    def test_24_plan_revision_preserves_original(self):
        e=event()
        revised=revise_event(e,{**e["frozen"],"stop":91},"synthetic revision")
        self.assertEqual(e["frozen"]["stop"],90)
        self.assertEqual(revised["history"][0]["old_frozen"]["stop"],90)
        self.assertEqual(revised["version"],2)
    def test_29_unexecuted_strategy_and_30_no_data_report(self):
        r=create_report({},Path("/not-found"),as_of="2026-01-01T00:00:00Z")
        self.assertEqual(r["status"],"BLOCKED")
        self.assertEqual(len(r["core_rows"]),61);self.assertEqual(len(r["reserve_rows"]),8)
        self.assertEqual(sum(x["pool"]=="global" for x in r["core_rows"]),37)
        self.assertEqual(sum(x["pool"]=="etf" for x in r["core_rows"]),24)
        self.assertTrue(all(len(x)==0 for x in r["boards"].values()))
        self.assertTrue(all(x["pa_status"]=="NOT_RUN" and x["g_status"]=="NOT_RUN" for x in r["core_rows"]))
        self.assertTrue(all(x["formal_status"]=="UNKNOWN" for x in r["core_rows"]))
        self.assertTrue(all(x["code"]=="BASELINE" for x in r["changes"]))
        with tempfile.TemporaryDirectory() as d:
            p=archive_report(r,d)
            with open(p["report_csv"],encoding="utf-8-sig") as f:self.assertEqual(len(list(csv.DictReader(f))),61)
            self.assertIn("第十章",Path(p["report_md"]).read_text())
            self.assertEqual(len(json.loads(Path(p["report_json"]).read_text())["core_rows"]),61)
            with self.assertRaises(FileExistsError):archive_report(r,d)
            r2=create_report({},Path("/not-found"),previous=r,as_of="2026-01-02T00:00:00Z")
            p2=archive_report(r2,d)
            self.assertTrue(Path(p["report_json"]).exists());self.assertNotEqual(p["report_json"],p2["report_json"])
    def test_current_structural_receipt_uses_real_known_clock_and_availability(self):
        import pandas as pd
        from dataclasses import replace
        from test_production_formal_replay import fixture,reviews,CUT
        from src.production.structure.formal_replay import inspect_formal_prefix,build_verified_snapshot
        from src.production.structure.registry import ZoneRegistry
        from src.production.__main__ import current_structural_receipt_ok
        frames,asset=fixture()
        deadline=CUT+pd.Timedelta(minutes=2)
        published=CUT+pd.Timedelta(seconds=30)
        frames["D1"].loc[CUT,"published_at"]=published
        frames["D1"].loc[CUT,"revision_published_at"]=published
        challenge=inspect_formal_prefix(frames,asset,CUT,decision_at=deadline)
        opts=reviews(challenge)
        opts["chronology_reviews"]=tuple(replace(r,decision_at=deadline,
            availability_sha256=challenge["availability_digests"][r.timeframe]) for r in opts["chronology_reviews"])
        with tempfile.TemporaryDirectory() as d, ZoneRegistry(Path(d)/"synthetic-current.sqlite") as reg:
            receipt=build_verified_snapshot(frames,asset,"SYNTHETIC-SCOPE",CUT,"D1",registry=reg,
                verified_at=pd.Timestamp.now(tz="UTC"),decision_at=deadline,**opts)
            self.assertTrue(receipt.proof_bound())
            self.assertTrue(current_structural_receipt_ok(receipt,frames,asset,"SYNTHETIC-SCOPE",receipt.registry_known_at))
            self.assertFalse(current_structural_receipt_ok(receipt,frames,asset,"SYNTHETIC-SCOPE",deadline))
            changed={**frames,"D1":frames["D1"].copy()}
            changed["D1"].loc[CUT,"revision_published_at"]=published+pd.Timedelta(seconds=1)
            self.assertFalse(current_structural_receipt_ok(receipt,changed,asset,"SYNTHETIC-SCOPE",receipt.registry_known_at))
    def test_recovery_report_distinguishes_observed_and_verified(self):
        from src.production.__main__ import recovery_summary
        required={"required_execution":["D1"]}
        technical={**required,"causal_replay_receipt":{"status":"COMPLETED"}}
        none=recovery_summary([required],[],previous_present=False)
        self.assertEqual(none["status"],"NOT_RUN")
        partial=recovery_summary([technical,required],[],previous_present=False)
        self.assertEqual(partial["status"],"PARTIAL")
        self.assertEqual(partial["technical_replay_assets_completed"],1)
        self.assertEqual(partial["formal_replay_assets_verified"],0)
        old=recovery_summary([], [{"recovery_status":"COMPLETED"},{"recovery_status":"UNKNOWN"},{"recovery_status":"UNCHANGED"}],previous_present=True)
        self.assertEqual(old["status"],"PARTIAL")
        self.assertEqual(old["prior_events_observed"],3)
        self.assertEqual(old["prior_events_recovered"],2)
    def test_final_bar_before_expiry(self):
        # New target reached before expiry, should be MISSED not EXPIRED.
        e=event(ttl=1);e["frozen"]["entry_style"]="limit"
        self.assertEqual(advance_event(e,[bar(2,123,110)])["status"],"MISSED")
if __name__=="__main__":unittest.main()
