"""Runtime G integration contract; all fixtures synthetic, never live results."""
from dataclasses import replace
from unittest import TestCase, mock
import pandas as pd
from src.production.g import FrozenZone,Obstacle,QuoteEvidence,CommonEvidence
from src.production.integration.g_adapter import (
    ApprovedGFrame,GZoneArchive,GObstacleArchive,GQuoteArchive,GAdapterInput,
    prefix_digest,run_g_adapter,decision_plan_from_g_event,
)
from src.production.decisions import combine_asset,rank_boards
from test_production_cost_basis import sample

def make():
    rows=[]
    for i in range(45):
        cl=102+(i%6-3)*.20
        op=cl+(.05 if i%2 else -.05)
        rows.append([op,cl+2,cl-2,cl])
    rows[-3:]=[[104,106,102,103],[103,105,101,102],[102.5,104,100.5,101]]
    rows += [[99.6,101.3,99.4,100.5],[100.8,103.2,100.3,102.5]]
    bars=pd.DataFrame(rows,columns=["open","high","low","close"],
                      index=pd.date_range("2020-01-01",periods=len(rows),tz="UTC"))
    bars["is_closed"]=1
    idx=bars.index
    cutoff=idx[-1]+pd.Timedelta(hours=2)
    f=ApprovedGFrame(bars,"snapshot","G11","XAU/USD","D1","approved synthetic",cutoff,
                     True,True,True,True,True)
    z=FrozenZone("zone",99.5,100.0,"support",3,44,"D1",4.5,True)
    za=GZoneArchive(z,"zone-archive","G11","D1",idx[44],idx[44],prefix_digest(bars,44),
                    "archived",True,idx[44])
    obstacle=Obstacle("target",110,110.4,"resistance",4,"horizontal",True,40,True)
    oa=GObstacleArchive((obstacle,),"obstacle-archive","G11","D1",45,idx[45],idx[45],
                        prefix_digest(bars,45),"causal_replay",True,True)
    ref=idx[-1]+pd.Timedelta(minutes=1)
    cur=cutoff-pd.Timedelta(minutes=1)
    qe=QuoteEvidence(102.6,47,102.6,47,.05,.05,True,True,True,True,
                     "fixture actual ask","fixture verified costs",True,
                     sample(instrument_id="G11",source="fixture verified costs"))
    qa=GQuoteArchive(qe,"quote-archive","G11","D1","ask",ref,cur,cutoff,
                     cutoff,idx[0],cutoff,True,True)
    c=CommonEvidence("S",(True,)*5,True,True,True,True)
    return GAdapterInput(f,za,oa,qa,c,{"MN":"up","W1":"up","D1":"up"},.01,"G1",cutoff,True,synthetic_fixture=True)


class GAdapterTests(TestCase):
    def assertBlocked(self,r,reason,attempted=False):
        self.assertEqual(r.status,"BLOCKED",r.reject_reasons)
        self.assertIn(reason,r.reject_reasons)
        self.assertIsNone(r.eligible)
        self.assertEqual(r.attempted,attempted)
        self.assertEqual(r.events,{})

    def test_positive_path_real_evidence_contract_on_synthetic_fixture(self):
        r=run_g_adapter(make())
        self.assertEqual(r.status,"COMPLETE",r.reject_reasons)
        self.assertTrue(r.attempted)
        self.assertTrue(r.eligible,(r.events["G1"].gates,r.events["G1"].score))
        self.assertEqual(set(r.events),{"G1"})
        self.assertEqual(r.events["G1"].confirmation_idx,46)
        self.assertEqual(r.evidence["signal_index"],45)
        event=r.events["G1"]
        plan=decision_plan_from_g_event(event,evidence=r.evidence)
        summary=combine_asset({"instrument_id":"G11","symbol":"XAU/USD","snapshot_id":"snapshot","pool":"global","asset_class":"GOLD",
                               "quality_grade":"S","checks_passed":5,
                               "pa_status":"NOT_RUN","g_status":"UNKNOWN"},[plan],allow_synthetic=True)
        self.assertTrue(summary["eligible"])
        self.assertEqual(summary["method_label"],"老耿交易法")
        self.assertEqual(summary["display_plan"]["path_id"],"G1")
        self.assertEqual(summary["display_plan"]["entry"],event.effective_entry)
        self.assertEqual(rank_boards([summary])["counts"]["global_opportunities"],1)

    def test_g2_g3_g4_all_execute_actual_formal_paths_and_score_independently(self):
        from test_production_g import gr_rows,gb_rows,mirror
        for path,rows,role,side,reference in (
            ("G2",mirror(gr_rows()),"resistance","bid",97.4),
            ("G3",gb_rows(),"resistance","ask",101.5),
            ("G4",mirror(gb_rows()),"support","bid",98.5),
        ):
            with self.subTest(path=path):
                req=make()
                b=req.frame.bars.copy()
                b.loc[:,["open","high","low","close"]]=rows
                short=side=="bid"
                lower,upper=(100,100.5) if short else (99.5,100)
                zone=replace(req.zone.zone,lower=lower,upper=upper,role=role)
                archive=replace(req.zone,zone=zone,prefix_sha256=prefix_digest(b,44))
                obstacle=replace(req.obstacles.obstacles[0],lower=89.6 if short else 110,
                    upper=90 if short else 110.4,role="support" if short else "resistance")
                obs=replace(req.obstacles,obstacles=(obstacle,),prefix_sha256=prefix_digest(b,45))
                q=replace(req.quote,side=side,quote=replace(req.quote.quote,
                    reference_price=reference,current_price=reference,
                    cost_basis=sample(instrument_id="G11",direction="short" if short else "long",source="fixture verified costs")))
                env={t:"down" if short else "up" for t in ("MN","W1","D1")}
                r=run_g_adapter(replace(req,frame=replace(req.frame,bars=b),zone=archive,
                    obstacles=obs,quote=q,environment=env,path=path))
                self.assertEqual(r.status,"COMPLETE",r.reject_reasons)
                event=r.events[path]
                self.assertTrue(r.eligible,(event.gates,event.notes,event.score))
                self.assertEqual(event.confirmation_idx,46)
                self.assertEqual(event.signal_idx,45)
                self.assertGreaterEqual(event.score,70)
                self.assertLessEqual(event.score,100)
                self.assertGreaterEqual(event.rr_net,1.5)
                if path in {"G3","G4"}:
                    self.assertEqual(event.retest_observations[0]["type"],"STANDARD")
                    self.assertEqual(event.stop,event.pre_stop)
                plan=decision_plan_from_g_event(event,evidence=r.evidence)
                summary=combine_asset({"instrument_id":"G11","symbol":"XAU/USD","snapshot_id":"snapshot","pool":"global","asset_class":"GOLD",
                    "quality_grade":"S","checks_passed":5,"pa_status":"NOT_RUN","g_status":"UNKNOWN"},[plan],allow_synthetic=True)
                self.assertTrue(summary["eligible"])
                self.assertEqual(summary["rank_score"],event.score)
                self.assertEqual(summary["display_plan"]["path_id"],path)
                self.assertEqual(summary["method_label"],"老耿交易法")

    def test_typed_cost_basis_required_and_synthetic_lane_explicit(self):
        req=make()
        self.assertBlocked(run_g_adapter(replace(req,synthetic_fixture=False)),"TYPED_ACTUAL_COST_BASIS_UNVERIFIED")
        q=replace(req.quote,quote=replace(req.quote.quote,cost_basis=None))
        self.assertBlocked(run_g_adapter(replace(req,quote=q)),"TYPED_ACTUAL_COST_BASIS_UNVERIFIED")

    def test_missing_evidence_not_run_and_blocks_before_replay(self):
        self.assertEqual(run_g_adapter(None).status,"NOT_RUN")
        with mock.patch("src.production.integration.g_adapter.replay_g") as replay:
            req=make()
            self.assertBlocked(run_g_adapter(replace(req,quote=None)),
                               "MISSING_APPROVED_FRAME_ZONE_OBSTACLES_QUOTE_OR_COMMON_EVIDENCE")
            replay.assert_not_called()

    def test_production_not_research_and_approved_only(self):
        r=make()
        for changes in ({"dataset":"v4.2-V"},{"approved":False},{"continuity_verified":None}):
            with self.subTest(changes=changes):
                self.assertBlocked(run_g_adapter(replace(r,frame=replace(r.frame,**changes))),
                                   "PRODUCTION_FRAME_NOT_APPROVED_OR_PROOF_MISSING")

    def test_timestamp_timezone_and_future_bars(self):
        r=make()
        self.assertBlocked(run_g_adapter(replace(r,cutoff="2020-02-17")),"CUTOFF_TIMEZONE_UNVERIFIED")
        self.assertBlocked(run_g_adapter(replace(r,cutoff=r.frame.bars.index[-2])),
                           "FRAME_AFTER_CUTOFF_OR_APPROVAL_MISMATCH")

    def test_missing_closed_flag_or_false_bar(self):
        r=make()
        self.assertBlocked(run_g_adapter(replace(r,frame=replace(r.frame,bars=r.frame.bars.drop(columns="is_closed")))),
                           "MISSING_CHRONOLOGICAL_COMPLETED_FRAME_OR_30_BAR_HISTORY")
        b=r.frame.bars.copy()
        b.iloc[-1,b.columns.get_loc("is_closed")]=0
        self.assertBlocked(run_g_adapter(replace(r,frame=replace(r.frame,bars=b))),"FRAME_OHLC_OR_COMPLETION_REJECTED")

    def test_zone_archive_retrospective(self):
        r=make()
        zone=replace(r.zone,as_of=r.frame.bars.index[46],max_input_bar_end=r.frame.bars.index[46])
        self.assertBlocked(run_g_adapter(replace(r,zone=zone)),"ZONE_ARCHIVE_RETROSPECTIVE_OR_WRONG_EVENT_AS_OF")

    def test_archive_created_too_late(self):
        r=make()
        zone=replace(r.zone,archived_at=r.frame.bars.index[45])
        self.assertBlocked(run_g_adapter(replace(r,zone=zone)),"ZONE_ARCHIVE_RECORDED_TOO_LATE_OR_UNKNOWN")

    def test_causal_replay_requires_attestation_and_exact_prefix(self):
        r=make()
        z=replace(r.zone,provenance="causal_replay",causality_verified=None)
        self.assertBlocked(run_g_adapter(replace(r,zone=z)),"ZONE_ARCHIVE_CAUSAL_PROOF_UNVERIFIED")
        z=replace(z,causality_verified=True,prefix_sha256="wrong")
        self.assertBlocked(run_g_adapter(replace(r,zone=z)),"ZONE_ARCHIVE_PREFIX_HASH_MISMATCH")

    def test_mutated_prefix_fails_but_later_bars_do_not_mutate_prefix(self):
        r=make()
        bars=r.frame.bars.copy()
        bars.iloc[10,0]+=0.01
        self.assertBlocked(run_g_adapter(replace(r,frame=replace(r.frame,bars=bars))),"ZONE_ARCHIVE_PREFIX_HASH_MISMATCH")
        b=r.frame.bars.copy()
        b.iloc[-1,0]+=0.01
        self.assertEqual(prefix_digest(b,44),prefix_digest(r.frame.bars,44))

    def test_signal_after_zone_and_obstacle_as_of_exact_match(self):
        r=make()
        self.assertBlocked(run_g_adapter(replace(r,obstacles=replace(r.obstacles,signal_index=44))),
                           "SIGNAL_NOT_AFTER_FROZEN_ZONE")
        bad=replace(r.obstacles,as_of=r.frame.bars.index[46])
        self.assertBlocked(run_g_adapter(replace(r,obstacles=bad)),"OBSTACLE_SET_ARCHIVE_RETROSPECTIVE_OR_WRONG_EVENT_AS_OF")

    def test_future_or_missing_obstacle_proof_rejected(self):
        r=make()
        for bad in (replace(r.obstacles.obstacles[0],available_idx=46),
                    replace(r.obstacles.obstacles[0],evidence_verified=None),
                    replace(r.obstacles.obstacles[0],kind="unsupported"),
                    replace(r.obstacles.obstacles[0],stars=None)):
            with self.subTest(bad=bad):
                self.assertBlocked(run_g_adapter(replace(r,obstacles=replace(r.obstacles,obstacles=(bad,)))),
                                   "OBSTACLE_UNKNOWN_RETROSPECTIVE_DUPLICATE_OR_INVALID")

    def test_incomplete_obstacle_gate(self):
        r=make()
        self.assertBlocked(run_g_adapter(replace(r,obstacles=replace(r.obstacles,complete=False))),
                           "FIRST_OBSTACLE_UNIVERSE_INCOMPLETE")

    def test_quote_side_scope_and_freshness(self):
        r=make()
        for change in ({"side":"bid"},{"instrument_id":"wrong"},{"freshness_verified":None}):
            with self.subTest(change=change):
                self.assertBlocked(run_g_adapter(replace(r,quote=replace(r.quote,**change))),
                                   "QUOTE_SCOPE_SIDE_FRESHNESS_OR_PROVENANCE_UNVERIFIED")

    def test_no_cost_estimate_or_unknown_validity(self):
        r=make()
        q=replace(r.quote.quote,costs_verified=False)
        self.assertBlocked(run_g_adapter(replace(r,quote=replace(r.quote,quote=q))),
                           "ACTUAL_QUOTE_REFERENCE_OR_COSTS_UNVERIFIED")
        q=replace(r.quote,cost_valid_through=r.quote.reference_at)
        self.assertBlocked(run_g_adapter(replace(r,quote=q)),"COST_EVIDENCE_NOT_APPLICABLE_AS_OF")

    def test_quote_as_of_after_future_rejected(self):
        r=make()
        q=replace(r.quote,verified_at=r.cutoff+pd.Timedelta(minutes=1))
        self.assertBlocked(run_g_adapter(replace(r,quote=q)),"QUOTE_RETROSPECTIVE_STALE_OR_AFTER_CUTOFF")

    def test_quote_timestamp_index_mismatch(self):
        r=make()
        q=replace(r.quote,quote=replace(r.quote.quote,reference_idx=46))
        self.assertBlocked(run_g_adapter(replace(r,quote=q)),"QUOTE_TIME_TO_EXECUTION_BAR_INDEX_MISMATCH")

    def test_quote_before_actual_confirmation_blocked_after_replay(self):
        r=make()
        q=replace(r.quote,reference_at=r.frame.bars.index[46]-pd.Timedelta(minutes=1),
                  quote=replace(r.quote.quote,reference_idx=46))
        self.assertBlocked(run_g_adapter(replace(r,quote=q)),"QUOTE_NOT_AFTER_ACTUAL_CONFIRMATION",True)

    def test_common_special_field_unknown_blocks(self):
        r=make()
        self.assertBlocked(run_g_adapter(replace(r,common=replace(r.common,necessary_checks=(True,True,True,True,None)))),
                           "COMMON_OR_SPECIAL_FIELD_EVIDENCE_UNVERIFIED")
        self.assertBlocked(run_g_adapter(replace(r,quote=replace(r.quote,special_fields_verified=None))),
                           "COMMON_OR_SPECIAL_FIELD_EVIDENCE_UNVERIFIED")

    def test_historical_signal_disagreement_blocks_after_replay(self):
        r=make()
        idx=r.frame.bars.index
        o=replace(r.obstacles,signal_index=46,as_of=idx[46],max_input_bar_end=idx[46],
                  prefix_sha256=prefix_digest(r.frame.bars,46))
        self.assertBlocked(run_g_adapter(replace(r,obstacles=o)),
                           "REPLAY_SIGNAL_DISAGREES_WITH_ARCHIVED_OBSTACLE_AS_OF",True)

    def test_verified_path_rr_failure_not_relabelled_eligible(self):
        r=make()
        q=replace(r.quote,quote=replace(r.quote.quote,current_price=108.0))
        result=run_g_adapter(replace(r,quote=q))
        self.assertEqual(result.status,"COMPLETE")
        self.assertFalse(result.eligible)
        self.assertNotEqual(result.events["G1"].status,"ELIGIBLE")
