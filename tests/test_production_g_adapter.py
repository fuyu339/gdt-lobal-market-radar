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

    def test_verified_later_quote_cannot_overwrite_earlier_terminal_bar(self):
        for row,expected in (
            ([102.6,103.,98.,102.5,1],"INVALID"),
            ([102.6,111.,98.,103.,1],"UNKNOWN"),
        ):
            with self.subTest(expected=expected):
                req=make()
                b=req.frame.bars.copy()
                stamp=b.index[-1]+pd.Timedelta(days=1)
                b.loc[stamp]=row
                cut=stamp+pd.Timedelta(hours=2)
                quote=replace(req.quote.quote,reference_price=111.,current_price=111.,
                              reference_idx=len(b),current_idx=len(b))
                q=replace(req.quote,quote=quote,reference_at=stamp+pd.Timedelta(minutes=1),
                          current_at=cut-pd.Timedelta(minutes=1),verified_at=cut,
                          cost_verified_at=cut,cost_valid_through=cut)
                r=run_g_adapter(replace(req,frame=replace(req.frame,bars=b,approved_as_of=cut),
                                        quote=q,cutoff=cut))
                self.assertEqual(r.status,"COMPLETE",r.reject_reasons)
                event=r.events["G1"]
                self.assertEqual(event.status,expected)
                self.assertEqual(event.transitions[-1]["idx"],47)
                self.assertIsNot(r.eligible,True)
                self.assertEqual("PATH_UNKNOWN" in event.flags,expected=="UNKNOWN")

    def test_terminal_g1_cannot_prove_other_unexamined_g_paths_false(self):
        req=make()
        asset={"instrument_id":"G11","symbol":"XAU/USD","snapshot_id":"snapshot",
               "pool":"global","asset_class":"GOLD","quality_grade":"S","checks_passed":5,
               "pa_status":"NO_SIGNAL","pa_analysis_completed":True,
               "g_status":"UNKNOWN","g_analysis_completed":False}
        for ref,expected in ((111.,None),(102.6,True)):
            q=replace(req.quote,quote=replace(req.quote.quote,reference_price=ref,current_price=ref))
            r=run_g_adapter(replace(req,quote=q))
            self.assertEqual(r.status,"COMPLETE",r.reject_reasons)
            event=r.events["G1"]
            self.assertIs(r.eligible,expected is True)
            result=combine_asset(asset,[decision_plan_from_g_event(event,evidence=r.evidence)],
                                 allow_synthetic=True)
            self.assertIs(result["pa_pass"],False)
            self.assertIs(result["g_pass"],expected)
            self.assertIs(result["eligible"],expected)
            self.assertEqual(rank_boards([result])["counts"]["global_opportunities"],int(expected is True))
            if expected is None:
                self.assertEqual(event.status,"MISSED")
                self.assertEqual(result["formal_status"],"UNKNOWN")
                self.assertIs(result["plans"][0]["eligible"],False)

    def test_raw_impulse_origin_is_not_a_standalone_g_obstacle(self):
        req=make()
        for kind in ("impulse_origin","fibonacci"):
            with self.subTest(kind=kind):
                near=replace(req.obstacles.obstacles[0],obstacle_id="raw-adjunct",lower=104,upper=104.2,kind=kind)
                obs=replace(req.obstacles,obstacles=(near,*req.obstacles.obstacles))
                result=run_g_adapter(replace(req,obstacles=obs))
                self.assertBlocked(result,"OBSTACLE_UNKNOWN_RETROSPECTIVE_DUPLICATE_OR_INVALID")

    def test_complete_archive_known_subthreshold_near_obstacle_does_not_block(self):
        req=make()
        far=req.obstacles.obstacles[0]
        near=replace(far,obstacle_id="below-frozen-minimum",lower=107,upper=107.4,stars=2.5)
        known=run_g_adapter(req)
        tested=run_g_adapter(replace(req,obstacles=replace(req.obstacles,obstacles=(near,far))))
        self.assertEqual(tested.status,"COMPLETE",tested.reject_reasons)
        baseline=known.events["G1"];event=tested.events["G1"]
        self.assertEqual(event.target_obstacle,far.obstacle_id)
        self.assertEqual((event.target,event.rr_net,event.score,event.score_breakdown),
                         (baseline.target,baseline.rr_net,baseline.score,baseline.score_breakdown))
        self.assertTrue(tested.eligible)
        receipt=tested.evidence["formal_path_rr_evidence"]
        self.assertEqual(receipt["synthetic_classification"],"QUALIFIED")
        self.assertEqual(receipt["classification"],"UNKNOWN")
        self.assertIsNone(receipt["formal_trade_eligible"])
        self.assertTrue(receipt["obstacle_universe_verified"])
        # At the exact frozen minimum the same independently known near
        # edge does qualify, so the engine must use it, not the farther one.
        nearer=replace(near,stars=3.)
        tested=run_g_adapter(replace(req,obstacles=replace(req.obstacles,obstacles=(nearer,far))))
        self.assertEqual(tested.status,"COMPLETE")
        event=tested.events["G1"]
        self.assertEqual(event.target_obstacle,nearer.obstacle_id)
        self.assertLess(event.rr_net,1.5)
        self.assertIsNot(tested.eligible,True)
        self.assertEqual(tested.evidence["formal_path_rr_evidence"]["synthetic_classification"],"PROVED_NEGATIVE")

    def test_subthreshold_only_audited_empty_and_unverified_near_remain_distinct(self):
        req=make()
        low=replace(req.obstacles.obstacles[0],stars=2.5)
        r=run_g_adapter(replace(req,obstacles=replace(req.obstacles,obstacles=(low,))))
        self.assertEqual(r.status,"COMPLETE")
        event=r.events["G1"]
        self.assertIs(event.gates["target"],False)
        self.assertIsNone(event.target)
        self.assertIsNone(event.rr_net)
        self.assertIsNot(r.eligible,True)
        for bad in (replace(low,evidence_verified=None),replace(low,stars=None),
                    replace(low,stars=-1.),replace(low,stars=True),replace(low,stars="2.5")):
            with self.subTest(bad=bad):
                r=run_g_adapter(replace(req,obstacles=replace(req.obstacles,obstacles=(bad,))))
                self.assertBlocked(r,"OBSTACLE_UNKNOWN_RETROSPECTIVE_DUPLICATE_OR_INVALID")
                self.assertEqual(r.evidence["formal_path_rr_evidence"]["classification"],"UNKNOWN")
        r=run_g_adapter(replace(req,obstacles=replace(req.obstacles,obstacles=(low,),complete=False)))
        self.assertBlocked(r,"FIRST_OBSTACLE_UNIVERSE_INCOMPLETE")

    def test_final_sixth_close_all_g_paths_expire_before_later_quote(self):
        from test_production_g import gr_rows,gb_rows,mirror
        for path,rows,role,side,first in (
            ("G1",gr_rows(),"support","ask",102.6),("G2",mirror(gr_rows()),"resistance","bid",97.4),
            ("G3",gb_rows(),"resistance","ask",101.5),("G4",mirror(gb_rows()),"support","bid",98.5),
        ):
            short=side=="bid"
            for n,tail,late,expected in ((5,None,first,"ELIGIBLE"),
                (6,None,first,"EXPIRED"),(6,None,89. if short else 111.,"EXPIRED"),
                (6,None,103. if short else 97.,"EXPIRED"),(7,None,first,"EXPIRED"),
                (6,"target",first,"COMPLETED"),(6,"stop",first,"INVALID"),(6,"both",first,"UNKNOWN")):
                with self.subTest(path=path,n=n,tail=tail,late=late):
                    req=make();b=req.frame.bars.copy()
                    b.loc[:,["open","high","low","close"]]=rows
                    for j in range(n):
                        neutral=[102.6+j*.1,103+j*.1,102.4+j*.1,102.8+j*.1]
                        if j==n-1 and tail:
                            neutral[1]=111. if tail in ("target","both") else neutral[1]
                            neutral[2]=97. if tail in ("stop","both") else neutral[2]
                        if short:neutral=mirror([neutral])[0]
                        b.loc[b.index[-1]+pd.Timedelta(days=1)]=neutral+[1]
                    cut=b.index[-1]+pd.Timedelta(hours=2)
                    zone=replace(req.zone.zone,lower=100 if short else 99.5,upper=100.5 if short else 100,role=role)
                    archive=replace(req.zone,zone=zone,prefix_sha256=prefix_digest(b,44))
                    far=replace(req.obstacles.obstacles[0],lower=89.6 if short else 110,
                                upper=90 if short else 110.4,role="support" if short else "resistance")
                    obs=replace(req.obstacles,obstacles=(far,),prefix_sha256=prefix_digest(b,45))
                    quote=replace(req.quote.quote,reference_price=first,current_price=late,
                        reference_idx=47,current_idx=len(b),
                        cost_basis=sample(instrument_id="G11",direction="short" if short else "long",source="fixture verified costs"))
                    q=replace(req.quote,side=side,quote=quote,reference_at=b.index[46]+pd.Timedelta(minutes=1),
                        current_at=cut-pd.Timedelta(minutes=1),verified_at=cut,cost_verified_at=cut,cost_valid_through=cut)
                    env={t:"down" if short else "up" for t in ("MN","W1","D1")}
                    r=run_g_adapter(replace(req,frame=replace(req.frame,bars=b,approved_as_of=cut),
                        zone=archive,obstacles=obs,quote=q,environment=env,path=path,cutoff=cut))
                    self.assertEqual(r.status,"COMPLETE",r.reject_reasons)
                    e=r.events[path]
                    self.assertEqual(e.status,expected)
                    histories=[x for x in e.transitions if x.get("history_freshness")==1]
                    if n>=6:
                        self.assertEqual(len(histories),1)
                        self.assertEqual(histories[0]["idx"],52)
                        self.assertEqual(e.score_breakdown["execution"],0)
                        self.assertIsNot(e.eligible,True)
                        plan=decision_plan_from_g_event(e,evidence=r.evidence)
                        self.assertEqual(plan["sixth_close_history_freshness"],1)
                        self.assertNotEqual(plan["status"],"ELIGIBLE")
                    else:self.assertEqual(histories,[])

    def test_sixth_bar_target_before_first_quote_missed_and_unavailable_sixth_blocked(self):
        req=make();b=req.frame.bars.copy()
        for j in range(6):
            b.loc[b.index[-1]+pd.Timedelta(days=1)]=[102.6,111. if j==5 else 103.,102.4,102.8,1]
        cut=b.index[-1]+pd.Timedelta(hours=2)
        quote=replace(req.quote.quote,reference_price=102.6,current_price=102.6,
                      reference_idx=len(b),current_idx=len(b))
        q=replace(req.quote,quote=quote,reference_at=b.index[-1]+pd.Timedelta(minutes=1),
            current_at=cut-pd.Timedelta(minutes=1),verified_at=cut,cost_verified_at=cut,cost_valid_through=cut)
        actual=replace(req,frame=replace(req.frame,bars=b,approved_as_of=cut),quote=q,cutoff=cut)
        r=run_g_adapter(actual);self.assertEqual(r.status,"COMPLETE",r.reject_reasons)
        e=r.events["G1"];self.assertEqual(e.status,"MISSED")
        self.assertEqual(e.transitions[-1]["history_freshness"],1)
        self.assertIs(e.eligible,False)
        for kind in ("unclosed","late_revision","continuity_unknown"):
            mutated=b.copy()
            if kind=="unclosed":mutated.loc[mutated.index[-1],"is_closed"]=0
            if kind=="late_revision":
                mutated["published_at"]=mutated.index
                mutated["revision_published_at"]=mutated.index
                mutated.loc[mutated.index[-1],"revision_published_at"]=cut+pd.Timedelta(minutes=1)
            frame=replace(actual.frame,bars=mutated,continuity_verified=kind!="continuity_unknown")
            rejected=run_g_adapter(replace(actual,frame=frame))
            self.assertEqual(rejected.status,"BLOCKED",rejected.reject_reasons)
            self.assertIsNone(rejected.eligible)
            self.assertEqual(rejected.events,{})

    def test_sixth_bar_adx_veto_precedes_expiry_and_suffix(self):
        import math
        from src.indicators import compute_indicators
        from src.production.g import adx_filter
        req=make();b=req.frame.bars.copy()
        # Deterministic synthetic OHLC: ADX filter passes confirmation and
        # fifth bar, but sixth is rising >=25 with minus DI dominant.
        for j in range(42):
            c=104+(42-j)*.05+.3*math.sin((42-j)*2*math.pi/6)
            b.iloc[j,:4]=[c+.03,c+.1,c-.1,c]
        for j in range(6):
            c=106.-j
            b.loc[b.index[-1]+pd.Timedelta(days=1)]=[c+.05,c+.2,c-.2,c,1]
        ind=compute_indicators(b)
        flags=[adx_filter(ind.adx.iloc[k],ind.adx.iloc[k-1],ind.plus_di.iloc[k],ind.minus_di.iloc[k],"long")
               for k in (46,51,52)]
        self.assertEqual(flags,[True,True,False])
        for suffix in (False,True):
            bars=b.copy()
            if suffix:bars.loc[bars.index[-1]+pd.Timedelta(days=1)]=[102.6,111.,98.,103.,1]
            cut=bars.index[-1]+pd.Timedelta(hours=2)
            zone=replace(req.zone,prefix_sha256=prefix_digest(bars,44))
            obs=replace(req.obstacles,prefix_sha256=prefix_digest(bars,45))
            quote=replace(req.quote.quote,reference_price=102.6,current_price=102.6,
                          reference_idx=47,current_idx=len(bars))
            q=replace(req.quote,quote=quote,reference_at=bars.index[46]+pd.Timedelta(minutes=1),
                current_at=cut-pd.Timedelta(minutes=1),verified_at=cut,cost_verified_at=cut,cost_valid_through=cut)
            r=run_g_adapter(replace(req,frame=replace(req.frame,bars=bars,approved_as_of=cut),
                zone=zone,obstacles=obs,quote=q,cutoff=cut))
            self.assertEqual(r.status,"COMPLETE",r.reject_reasons)
            e=r.events["G1"]
            self.assertEqual(e.status,"INVALID")
            self.assertEqual(e.transitions[-1],{"state":"INVALID","idx":52,
                "reason":"CURRENT_ADX_DIRECTION_FILTER_DENIED","history_freshness":1})
            self.assertIs(e.eligible,False)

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

    def test_frozen_zone_identity_requires_real_version(self):
        # Same original immutable-zone version contract as PA adapter.
        r=make()
        for v in (None,"","  ","UNKNOWN","N/A","NOT_RUN",True,0):
            bad=replace(r.zone,zone=replace(r.zone.zone,version=v))
            self.assertBlocked(run_g_adapter(replace(r,zone=bad)),
                               "HISTORICAL_ZONE_VALIDITY_OR_MW_LINK_UNVERIFIED")
        for v in (3,"synthetic-version-hash"):
            good=replace(r.zone,zone=replace(r.zone.zone,version=v))
            result=run_g_adapter(replace(r,zone=good))
            self.assertTrue(result.eligible,result.reject_reasons)
            plan=decision_plan_from_g_event(result.events["G1"],evidence=result.evidence)
            self.assertEqual(plan["zone_version"],v)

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

    def test_reference_quote_in_interbar_gap_cannot_qualify_completed_bar(self):
        # Reuse actual engine fixture and append one safe synthetic D1 bar,
        # with a documented gap between previous close and next start.
        r=make();b=r.frame.bars.copy()
        last=b.index[-1]+pd.Timedelta(days=1)
        b.loc[last]=[102.5,104.5,102.4,103.5,1]
        b["bar_start"]=b.index-pd.Timedelta(hours=20)
        cutoff=last+pd.Timedelta(hours=2)
        f=replace(r.frame,bars=b,approved_as_of=cutoff)
        z=replace(r.zone,prefix_sha256=prefix_digest(b,44))
        o=replace(r.obstacles,prefix_sha256=prefix_digest(b,45))
        start=b.bar_start.iloc[-1]
        q=replace(r.quote,reference_at=start,current_at=cutoff-pd.Timedelta(minutes=1),verified_at=cutoff,
            cost_verified_at=cutoff,cost_valid_through=cutoff,
            quote=replace(r.quote.quote,reference_idx=47,current_idx=48,reference_at_open=True,current_price=102.6))
        request=replace(r,frame=f,zone=z,obstacles=o,quote=q,cutoff=cutoff)
        # The first valid quote at the actual new bar's open is permitted.
        # A reference after the open is also permitted if not claimed at-open.
        for ts,at_open in ((start,True),(start+pd.Timedelta(minutes=1),False)):
            valid=run_g_adapter(replace(request,quote=replace(q,reference_at=ts,
                quote=replace(q.quote,reference_at_open=at_open))))
            self.assertEqual(valid.status,"COMPLETE",valid.reject_reasons)
            self.assertTrue(valid.eligible,valid.events["G1"].notes)
            plan=decision_plan_from_g_event(valid.events["G1"],evidence=valid.evidence)
            row=combine_asset({"instrument_id":"G11","symbol":"XAU/USD","snapshot_id":"snapshot","pool":"global",
                "asset_class":"GOLD","quality_grade":"S","checks_passed":5,"pa_status":"NOT_RUN","g_status":"UNKNOWN"},
                [plan],allow_synthetic=True)
            self.assertTrue(row["eligible"])
            self.assertFalse(combine_asset({**row,"pa_status":"NOT_RUN","g_status":"UNKNOWN"},[plan])["eligible"] is True)
        # Between the preceding close and recorded start is not this bar.
        # The unpatched adapter actually produced an eligible synthetic
        # event for this same request when reference_at_open was False.
        for ts in (b.index[-2]+pd.Timedelta(hours=2),start-pd.Timedelta(microseconds=1),b.index[-2]):
            bad=replace(q,reference_at=ts,quote=replace(q.quote,reference_at_open=False))
            self.assertBlocked(run_g_adapter(replace(request,quote=bad)),
                               "QUOTE_TIME_TO_EXECUTION_BAR_INDEX_MISMATCH")
        # At-open flag cannot be supplied for a later timestamp.
        self.assertBlocked(run_g_adapter(replace(request,quote=replace(q,reference_at=start+pd.Timedelta(minutes=1)))),
                           "FIRST_QUOTE_AT_OPEN_CLAIM_MISMATCH")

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
