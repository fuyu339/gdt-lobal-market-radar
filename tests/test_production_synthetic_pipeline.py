"""End-to-end synthetic pipeline boundary + independent adapter/board wiring."""
import json
from pathlib import Path
import tempfile
import unittest
from src.production.integration.synthetic_pipeline import run_synthetic_pipeline, archive_synthetic, LANE
from src.production.decisions import combine_asset, rank_boards
from src.production.integration.g_adapter import decision_plan_from_g_event
from test_production_pa_g_scope import shared_fixture

class SyntheticPipelineTests(unittest.TestCase):
    def test_synthetic_quotes_reconstruct_generated_ohlc_and_cost_is_not_formal(self):
        from src.production.integration.synthetic_pipeline import synthetic_frames,synthetic_quote_stream,synthetic_cost_basis
        from src.production.costs import review_cost_basis,validate_cost_basis
        import pandas as pd
        f=synthetic_frames()["H4"]
        q=synthetic_quote_stream(f)
        self.assertEqual(len(q),4*len(f))
        self.assertTrue(q.index.is_monotonic_increasing)
        self.assertTrue(q.index.is_unique)
        for i,(_,r) in enumerate(f.iterrows()):
            a=q.iloc[4*i:4*i+4].mid
            self.assertEqual((a.iloc[0],a.max(),a.min(),a.iloc[-1]),tuple(r[k] for k in ("open","high","low","close")))
            self.assertTrue((q.iloc[4*i:4*i+4].ask>q.iloc[4*i:4*i+4].bid).all())
        for direction in ("long","short"):
            c=synthetic_cost_basis("G04",direction,q)
            receipt=review_cost_basis(c)
            self.assertEqual(receipt.status,"SYNTHETIC_VERIFIED")
            self.assertAlmostEqual(receipt.win,.01)
            self.assertFalse(validate_cost_basis(c,expected_win=.01,expected_loss=.01,expected_source=c.source))
            self.assertTrue(validate_cost_basis(c,expected_win=.01,expected_loss=.01,expected_source=c.source,allow_synthetic=True))

    def test_nested_raw_bars_produce_nonempty_diagnostic_attention_not_formal_boards(self):
        from src.production.integration.synthetic_pipeline import run_positive_synthetic_candidates
        r=run_positive_synthetic_candidates()
        self.assertEqual(r["candidate_board_counts"],{
            "global_attention":1,"etf_attention":1,"global_opportunities":0,"etf_opportunities":0})
        self.assertEqual(set(r["board_counts"].values()),{0})
        self.assertEqual(r["market_data_rows"],0)
        self.assertGreater(r["synthetic_quote_rows"],0)
        # §12.4 pending completion: the earlier preguard candidate-event
        # expectation no longer applies. Regenerated raw fixture still
        # supplies both diagnostic attention boards, but no G birth. Do not
        # manufacture an event or a qualified opportunity to fill the report.
        self.assertEqual(r["events"],[])
        for audit in r["candidate_structure_audit"].values():
            core=audit["candidate_core_diagnostics"]
            self.assertFalse(core["formal_qualified"])
            self.assertEqual(core["formal_adapter_status"],"NOT_RUN")
            self.assertEqual(len(core["pa_candidate_results"]),14)
            self.assertEqual(len(core["g_path_results"]),16)
            self.assertGreater(core["candidate_obstacle_count"],0)
            self.assertEqual(core["events"],[])
            paths=core["g_path_results"]
            self.assertEqual(sum(g["status"]=="WATCH" for g in paths),8)
            self.assertEqual(sum(g["status"]=="NOT_APPLICABLE" for g in paths),8)
            self.assertTrue(all(g["event_id"] is None and g["signal_idx"] is None for g in paths))
            self.assertTrue(all(g["status"]!="ELIGIBLE" for g in paths))
            self.assertTrue(all("AWAIT_FIRST_TOUCH_OR_CLOSED_BREAKOUT" in g["notes"] for g in paths if g["status"]=="WATCH"))
            self.assertTrue(all("ZONE_ROLE_NOT_APPLICABLE" in g["notes"] for g in paths if g["status"]=="NOT_APPLICABLE"))
            methods=audit["structure"]["method_reviews"]
            pending=[p["impulse_origin"] for p in methods.values() if p["impulse_origin"]["candidate_count"]>0]
            self.assertTrue(pending)
            self.assertTrue(all(p["status"]=="UNKNOWN" and "IMPULSE_COMPLETION_AND_POSITION_PROOF_UNVERIFIED" in p["reasons"] for p in pending))
        for key in ("global_attention","etf_attention"):
            row,=r["candidate_boards"][key]
            self.assertTrue(row["candidate_only"])
            self.assertFalse(row["formal_eligible"])
            self.assertGreaterEqual(row["attention"],50)
            self.assertGreaterEqual(row["zone_stars"],3.5)
        for row in r["rows"]:
            self.assertFalse(row["structure_qualified"])
            self.assertIsNone(row["eligible"])
            self.assertIsNone(row["rank_score"])

    def test_auto_structure_to_preflight_or_rank_and_separate_archive(self):
        with tempfile.TemporaryDirectory() as td:
            report=run_synthetic_pipeline(output=td)
            self.assertEqual(report["lane"],LANE)
            self.assertEqual(report["market_data_rows"],0)
            self.assertGreater(report["synthetic_rows"],0)
            self.assertFalse(report["formal_eligible"])
            self.assertEqual(len(report["rows"]),2)
            for row in report["rows"]:
                self.assertIn("synthetic_calculation",row)
                self.assertNotEqual(row["formal_status"],"NO_SIGNAL")
                self.assertIsNone(row["eligible"])
                self.assertIsNone(row["rank_score"])
                self.assertFalse(row["pa_analysis_completed"])
                self.assertFalse(row["g_analysis_completed"])
            self.assertEqual(report["board_counts"],{
                 "global_attention":0,"global_opportunities":0,
                 "etf_attention":0,"etf_opportunities":0})
            target,=Path(td).glob("SYNTHETIC_ONLY/*")
            saved=json.loads((target/"synthetic-report.json").read_text())
            self.assertEqual(saved,report)
            import sqlite3
            from contextlib import closing
            with closing(sqlite3.connect(target/"synthetic-audit.sqlite")) as con:
                self.assertEqual(con.execute("pragma integrity_check").fetchone(),("ok",))
                self.assertEqual(con.execute("select count(*) from assets").fetchone(),(2,))
                self.assertEqual(con.execute("select count(*) from boards").fetchone(),(4,))
                self.assertEqual(con.execute("select count(*) from events").fetchone(),(0,))
            self.assertTrue((target/"synthetic-report.html").exists())
            self.assertTrue((target/"synthetic-assets.csv").exists())
            self.assertFalse((Path(td)/"latest.json").exists())
            second=archive_synthetic(report,td)
            self.assertNotEqual(second,target)
            self.assertTrue(target.exists())

    def test_real_adapter_scores_can_reach_four_boards_without_synthetic_promotion(self):
        # Separate existing explicit reviewed fixture, not automatic OHLC
        # pipeline; scores returned by actual PA and G adapters, not assigned.
        pa,g,asset=shared_fixture()
        self.assertEqual(pa["status"],"RUN")
        self.assertTrue(g.eligible)
        gp=decision_plan_from_g_event(g.events["G1"],evidence=g.evidence)
        decision=combine_asset({**asset,"snapshot_id":"snapshot","pool":"global",
                                "pa_status":"UNKNOWN","g_status":"UNKNOWN"},[*pa["plans"],gp],allow_synthetic=True)
        ranked=rank_boards([decision])
        self.assertEqual(len(ranked["boards"]),4)
        self.assertEqual(ranked["counts"]["global_opportunities"],1)
        self.assertEqual(ranked["boards"]["global_opportunities"][0]["rank_score"],77)
        self.assertEqual(sorted(p["score"] for p in decision["qualified_plans"]),[72,77])
        self.assertEqual(decision["method_label"],"老耿交易法＋裸K线交易法")
        self.assertEqual(ranked["counts"]["etf_opportunities"],0)
        self.assertEqual(ranked["counts"]["global_attention"],0)
