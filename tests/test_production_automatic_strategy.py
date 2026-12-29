"""Synthetic raw inputs and fail-closed automatic strategy bridge contracts."""
import unittest
from dataclasses import replace
import pandas as pd
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput,_quote_prefix,_cost,_first_after,evaluate_automatic_candidates,evaluate_synthetic_candidate_core
from test_production_cost_basis import sample
from src.production.g import CommonEvidence

class AutomaticStrategyTests(unittest.TestCase):
    def setUp(self):
        self.t=pd.Timestamp("2025-01-01T12:00Z")
        self.idx=pd.DatetimeIndex([self.t-pd.Timedelta(minutes=2),self.t-pd.Timedelta(minutes=1),self.t])
        self.q=pd.DataFrame({"bid":[100.,100.1,100.2],"ask":[100.02,100.12,100.22]},index=self.idx)
        self.asset={"instrument_id":"G04","symbol":"EUR/USD","quality_grade":"A","checks_passed":5,"common_data_pass":True}
        self.arch=QuoteArchiveInput(self.q,"G04","D1","fixture","SYNTHETIC",self.idx[0]-pd.Timedelta(seconds=1),
            self.t,self.t,True,True)
        self.cost=TimedCostInput(sample(),self.idx[0],self.t,self.idx[0])
    def test_earliest_two_sided_quote_and_same_scope_timed_cost(self):
        q=_quote_prefix(self.arch,self.asset,"D1",self.t,True)
        at=_first_after(q,self.arch,self.idx[0])
        self.assertEqual(at,self.idx[1])
        self.assertEqual(_cost(self.cost,self.arch,q,at,self.t,"G04","long",True),(.05,.05))
        with self.assertRaisesRegex(ValueError,"SPREAD"):
            _cost(replace(self.cost,basis=replace(self.cost.basis,observed_spread=.03)),self.arch,q,at,self.t,"G04","long",True)
        with self.assertRaisesRegex(ValueError,"TIME_SCOPE"):
            _cost(replace(self.cost,valid_through=at),self.arch,q,at,self.t,"G04","long",True)
        with self.assertRaisesRegex(ValueError,"LANE"):
            _quote_prefix(self.arch,self.asset,"D1",self.t,False)
    def test_quote_time_and_completeness_fail_closed(self):
        for a in (replace(self.arch,verified_at=self.idx[1]),replace(self.arch,complete_verified=False),
                  replace(self.arch,known_through=self.idx[1]),replace(self.arch,source="")):
            with self.assertRaises(ValueError):
                _quote_prefix(a,self.asset,"D1",self.t,True)
        with self.assertRaisesRegex(ValueError,"COVERAGE"):
            _first_after(self.q,self.arch,self.idx[0]-pd.Timedelta(days=1))
    def test_unreviewed_structure_cannot_be_promoted_from_synthetic_ohlc(self):
        b=pd.DataFrame(dict(open=[100.]*3,high=[101.]*3,low=[99.]*3,close=[100.]*3,is_closed=True),index=self.idx)
        r=evaluate_automatic_candidates({"D1":b},self.asset,"synthetic",self.t,"D1",{},self.arch,
            {"long":self.cost},CommonEvidence("A",(True,)*5,True,True,True,True),tick_size=.01,synthetic_fixture=True)
        self.assertEqual(r["status"],"PARTIAL")
        self.assertFalse(r["inventory_verified"])
        self.assertEqual(r["plans"],[])
        self.assertIn("NO_PROOF_BOUND_REVIEWED_HISTORICAL_SNAPSHOT",r["reasons"])

    def test_independent_review_geometry_only_is_not_a_formal_snapshot(self):
        from src.production.structure.reviewer import review_automatic_structure
        idx=pd.date_range(end=self.t,periods=25,freq="4h")
        rows=pd.DataFrame(dict(open=[100.]*25,high=[100.3]*25,low=[99.7]*25,
            close=[100.]*25,is_closed=True,instrument_id="G04"),index=idx)
        frames={t:rows.copy() for t in ("MN","W1","D1","H4")}
        audit=review_automatic_structure(frames,self.t,instrument_id="G04",event_frame=rows)
        self.assertTrue(audit.proof_bound())
        self.assertFalse(audit.obstacle_set_verified)
        r=evaluate_automatic_candidates(frames,self.asset,"synthetic",self.t,"D1",{self.t:audit},
            self.arch,{"long":self.cost},CommonEvidence("A",(True,)*5,True,True,True,True),
            tick_size=.01,synthetic_fixture=True)
        self.assertFalse(r["inventory_verified"])
        self.assertEqual(r["plans"],[])
        evidence=r["structure_review_audits"][0]
        self.assertTrue(evidence["proof_bound"])
        self.assertEqual(evidence["method_result_count"],28)
        self.assertEqual(evidence["status"],"GEOMETRY_ONLY_NOT_FORMAL")
        # The same actual computed review may supply diagnostic evidence,
        # but a raw density barrier already spanning entry blocks price order.
        from src.production.integration.automatic_strategy import diagnose_reviewed_rr
        end=self.t+pd.Timedelta(minutes=1)
        qq=pd.concat([self.q,pd.DataFrame({"bid":[100.2],"ask":[100.22]},index=[end])])
        arch=replace(self.arch,quotes=qq,known_through=end,verified_at=end)
        costs={"long":replace(self.cost,valid_through=end)}
        d=diagnose_reviewed_rr(frames,rows,audit,arch,costs,self.asset,"D1",end,
            direction="long",signal_at=self.t,entry_after=self.t,stop=99.0,tick_size=.01,synthetic_fixture=True)
        self.assertEqual(d["reference_at"],str(end))
        self.assertIsNone(d["formal_rr"])
        self.assertFalse(d["formal_eligible"])
        self.assertIsNone(d["provisional_rr"])
        self.assertIn("RAW_BARRIER_PRICE_ORDER_OR_CURRENT_BOUNDARY_FAILED",d["reasons"])
        changed=rows.copy();changed.iloc[0,changed.columns.get_loc("high")]=100.4
        bad=diagnose_reviewed_rr(frames,changed,audit,arch,costs,self.asset,"D1",end,
            direction="long",signal_at=self.t,entry_after=self.t,stop=99.0,tick_size=.01,synthetic_fixture=True)
        self.assertIn("INDEPENDENT_REVIEW_PREFIX_MISMATCH",bad["reasons"])

    def test_synthetic_core_requires_explicit_lane_and_prefix_bound_view(self):
        from src.production.structure.automatic import calculate_automatic_structure
        idx=pd.date_range(end=self.t,periods=25,freq="4h")
        rows=pd.DataFrame(dict(open=[100.]*25,high=[100.3]*25,low=[99.7]*25,
            close=[100.]*25,is_closed=True),index=idx)
        frames={t:rows.copy() for t in ("MN","W1","D1","H4")}
        auto=calculate_automatic_structure(frames,self.t,event_frame=rows)
        r=evaluate_synthetic_candidate_core(frames,"D1",{self.t:auto},self.t,instrument="EUR/USD",tick_size=.01)
        self.assertEqual(r["status"],"NOT_RUN")
        r=evaluate_synthetic_candidate_core(frames,"D1",{self.t:auto},self.t,instrument="EUR/USD",tick_size=.01,synthetic_fixture=True)
        self.assertEqual(r["plans"],[])
        self.assertNotIn("NO_PREFIX_BOUND_CANDIDATE_VIEW",r["reasons"])
        frames["D1"].iloc[0,frames["D1"].columns.get_loc("high")]=100.4
        r=evaluate_synthetic_candidate_core(frames,"D1",{self.t:auto},self.t,instrument="EUR/USD",tick_size=.01,synthetic_fixture=True)
        self.assertIn("NO_PREFIX_BOUND_CANDIDATE_VIEW",r["reasons"])
        self.assertFalse(r["formal_eligible"])

    def test_actual_lane_requires_source_receipt_and_exact_quote_digest(self):
        from src.production.integration.automatic_strategy import _hash
        a=replace(self.arch,evidence_kind="ACTUAL")
        with self.assertRaisesRegex(ValueError,"SOURCE_AUTHORITY"):
            _quote_prefix(a,self.asset,"D1",self.t,False)
        digest=_hash([(str(t),float(r.bid),float(r.ask)) for t,r in self.q.iterrows()])
        a=replace(a,source_reference="isolated contract-test receipt",source_authorization_verified=True,prefix_sha256=digest)
        self.assertEqual(len(_quote_prefix(a,self.asset,"D1",self.t,False)),3)
        changed=self.q.copy();changed.iloc[0,changed.columns.get_loc("ask")]+=.01
        with self.assertRaisesRegex(ValueError,"PREFIX_PROOF"):
            _quote_prefix(replace(a,quotes=changed),self.asset,"D1",self.t,False)
        c=replace(self.cost,basis=replace(self.cost.basis,evidence_kind="ACTUAL"))
        with self.assertRaisesRegex(ValueError,"SOURCE_RECEIPT"):
            _cost(c,a,self.q,self.idx[1],self.t,"G04","long",False)
        c=replace(c,source_reference="isolated cost tariff receipt",source_verified=True)
        self.assertEqual(_cost(c,a,self.q,self.idx[1],self.t,"G04","long",False),(.05,.05))

    def test_off_tick_quote_blocks_before_strategy(self):
        b=pd.DataFrame(dict(open=[100.]*3,high=[101.]*3,low=[99.]*3,close=[100.]*3,is_closed=True),index=self.idx)
        q=self.q.copy();q.iloc[1,q.columns.get_loc("ask")]+=.003
        r=evaluate_automatic_candidates({"D1":b},self.asset,"synthetic",self.t,"D1",{},replace(self.arch,quotes=q),
            {"long":self.cost},CommonEvidence("A",(True,)*5,True,True,True,True),tick_size=.01,synthetic_fixture=True)
        self.assertIn("QUOTE_OFF_VERIFIED_TICK_GRID",r["reasons"])
        self.assertFalse(r["plans"])

    def test_scoped_barrier_uses_actual_review_and_blocks_tampered_source(self):
        from src.production.structure.reviewer import review_automatic_structure
        from src.production.integration.automatic_strategy import validate_scoped_first_barrier
        iid="SYNTHETIC_LEDGER_TEST";source="SYNTHETIC_LEDGER_SOURCE"
        idx=pd.date_range(end=self.t,periods=25,freq="4h")
        b=pd.DataFrame(dict(open=[100.]*25,high=[100.3]*25,low=[99.7]*25,close=[100.]*25,
            is_closed=True,instrument_id=iid,source_id=source,published_at=idx),index=idx)
        frames={t:b.copy() for t in ("MN","W1","D1","H4")}
        scope={"lane":"SYNTHETIC_ONLY","instrument_id":iid,"source_id":source,"no_corporate_actions":True,"reference":"synthetic deterministic no adjustments"}
        r=review_automatic_structure(frames,self.t,instrument_id=iid,event_frame=b,synthetic_gap_scope=scope)
        args=dict(instrument_id=iid,cutoff=self.t,execution_tf="D1",direction="long",origin=100.,synthetic_gap_scope=scope,synthetic_fixture=True)
        res=validate_scoped_first_barrier(frames,b,r,**args)
        self.assertFalse(res["formal_eligible"]);self.assertFalse(res["first_obstacle_verified"])
        self.assertEqual(res["method_count"],28)
        self.assertEqual(res["candidate_receipt_count"],len(r.candidate_receipts))
        self.assertIn("fusion_receipt",res)
        self.assertEqual(res["scope_disposition"],"UNRESOLVED_SCOPE")
        self.assertIn("INDEPENDENT_SYNTHETIC_CALENDAR_UNVERIFIED",res["reasons"])
        changed=b.copy();changed.iloc[0,changed.columns.get_loc("high")]=100.4
        bad=validate_scoped_first_barrier(frames,changed,r,**args)
        self.assertIn("INDEPENDENT_REVIEW_PREFIX_MISMATCH",bad["reasons"])
        fake=replace(r,candidate_receipts=r.candidate_receipts[:-1])
        bad=validate_scoped_first_barrier(frames,b,fake,**args)
        self.assertIn("INDEPENDENT_REVIEW_SCOPE_OR_DIGEST_MISMATCH",bad["reasons"])

    def test_standalone_ch29_never_uses_impulse_or_fibonacci_as_target(self):
        from types import SimpleNamespace
        from src.production.integration.automatic_strategy import _standalone_reviewed_barriers
        def row(method,zid,role="resistance"):
            return ("D1",method,zid,role,101.,101.2,str(self.t))
        def receipt(method,zid,disp,ids=()):
            return {"timeframe":"D1","method":method,"zone_id":zid,"disposition":disp,
                    "reaction_event_ids":ids,"reaction_ledger":tuple(range(len(ids))),
                    "role_status":"VALID","current_role":"resistance","original_role":"resistance","role_audit_digest":"fixture"}
        review=SimpleNamespace(verified_horizontal_obstacles=(row("horizontal","one"),row("horizontal","two")),
            verified_auxiliary_obstacles=(row("impulse_origin","imp"),row("fibonacci","fib"),row("density","density","both")),
            verified_converted_obstacles=(),unresolved_obstacle_candidates=(),
            candidate_receipts=(receipt("horizontal","one","VERIFIED_HORIZONTAL",("a",)),
              receipt("horizontal","two","VERIFIED_HORIZONTAL",("a","b")),
              receipt("impulse_origin","imp","VERIFIED_AUXILIARY"),receipt("fibonacci","fib","VERIFIED_AUXILIARY"),
              {**receipt("density","density","VERIFIED_AUXILIARY"),"current_role":"both"}))
        known,unknown,adjuncts=_standalone_reviewed_barriers(review)
        self.assertEqual({x[2] for x in known},{"two","density"})
        self.assertEqual({x[2] for x in unknown},{"one","imp","fib"})
        self.assertEqual({x[2] for x in adjuncts},{"imp","fib"})

    def test_independent_full_horizontal_ledger_not_capped_display_or_aux_stars(self):
        from types import SimpleNamespace
        from src.production.integration.automatic_strategy import _independent_fused_sr
        def hz(zid,n,method="horizontal",role="resistance"):
            return SimpleNamespace(zone_id=zid,kind=role,zone_lower=101.,zone_upper=101.2,
                    evidence_types=(method,),confirmed_at=self.t,test_count=n,reactions=tuple(range(min(n,5))))
        def receipt(z,anchors,method="horizontal"):
            return {"current_role":z.kind,"original_role":z.kind,"role_status":"VALID",
                "geometry":(101.,101.2),"disposition":"VERIFIED_HORIZONTAL" if method=="horizontal" else "VERIFIED_AUXILIARY",
                "role_audit_digest":"fixture","basis":"independent fixture role","reaction_event_ids":tuple("id"+str(i) for i in anchors),
                "reaction_ledger":tuple((i,i+2,i+3,.6,str(self.t)) for i in anchors)}
        z=hz("z",7);r=receipt(z,[0,5,10,15,20,25,30])
        out=_independent_fused_sr("resistance","D1",[z],[r])
        self.assertEqual(out["distinct_horizontal_tests"],7)
        self.assertEqual(out["local_stars_lower_bound"],3.)
        aux=hz("aux",0,"impulse_origin");a=receipt(aux,[],"impulse_origin")
        one=hz("one",1);ro=receipt(one,[0])
        self.assertEqual(_independent_fused_sr("resistance","D1",[one,aux],[ro,a])["local_stars_lower_bound"],1.)
        self.assertIsNone(_independent_fused_sr("resistance","D1",[z,aux],[r,{**a,"current_role":"support"}]))
        self.assertIsNone(_independent_fused_sr("resistance","D1",[z],[{**r,"reaction_ledger":r["reaction_ledger"][:-1]}]))
        two=hz("two",2);rt=receipt(two,[0,5])
        self.assertEqual(_independent_fused_sr("resistance","D1",[one,two],[ro,rt])["distinct_horizontal_tests"],2)

    def test_scoped_g_prior_selects_actual_execution_zone_not_display_reaction_subset(self):
        from src.production.structure import ProductionZone
        from src.production.integration.automatic_strategy import _prior_scoped_g_candidate
        # A candidate overlap association can legally exist without a local
        # credited test. Selection is not independent freeze or strategy approval.
        z=ProductionZone("child","D1","support",100.,100.2,(),self.t,self.t,0,0,0,None,
            zone_stars=2.,parent_zone_id="parent",parent_stars=3.5)
        wrong=replace(z,timeframe="H4")
        prior={"zones":{"D1":(z,),"H4":(wrong,)},
            "strategy_candidate_view":{"reaction_proven_zones":{"D1":()}}}
        self.assertIs(_prior_scoped_g_candidate(prior,"D1","child"),z)
        self.assertIsNone(_prior_scoped_g_candidate({"zones":{"D1":(wrong,)}},"D1","child"))
        self.assertIsNone(_prior_scoped_g_candidate({"zones":{"D1":(z,z)}},"D1","child"))
        self.assertIsNone(_prior_scoped_g_candidate({"zones":{"D1":(replace(z,active=False),)}},"D1","child"))
        self.assertIsNone(_prior_scoped_g_candidate({"zones":{"D1":(replace(z,parent_stars=3.),)}},"D1","child"))
        self.assertIsNone(_prior_scoped_g_candidate({"zones":{"D1":(replace(z,role_status="PENDING"),)}},"D1","child"))
        self.assertIsNone(_prior_scoped_g_candidate(prior,"D1","missing"))
        self.assertIsNone(_prior_scoped_g_candidate(prior,"W1","child"))

    def test_scoped_g_bridge_cannot_accept_manual_zone_or_non_synthetic_lane(self):
        from src.production.integration.automatic_strategy import evaluate_scoped_synthetic_g
        idx=pd.date_range(end=self.t,periods=25,freq="4h")
        b=pd.DataFrame(dict(open=[100.]*25,high=[100.3]*25,low=[99.7]*25,close=[100.]*25,is_closed=True),index=idx)
        frames={k:b.copy() for k in ("MN","W1","D1","H4")}
        args=dict(freeze=idx[-2],zone_id="unproven-manual-zone",path="G1",cutoff=self.t,
                  tick_size=.01,synthetic_gap_scope=None)
        no=evaluate_scoped_synthetic_g(frames,b,self.arch,{"long":self.cost},self.asset,**args)
        self.assertIn("EXPLICIT_SYNTHETIC_LANE_REQUIRED",no["reasons"])
        blocked=evaluate_scoped_synthetic_g(frames,b,self.arch,{"long":self.cost},self.asset,**args,synthetic_fixture=True)
        self.assertIn("PRIOR_REACTION_PARENT_CANDIDATE_NOT_FOUND",blocked["reasons"])
        self.assertFalse(blocked["formal_eligible"]);self.assertEqual(blocked["plans"],[])
        self.assertIsNone(blocked["scoped_rr"]);self.assertIsNone(blocked["G_Pass"])

    def test_scoped_barrier_tie_matches_canonical_g_id_without_changing_distance(self):
        from src.production.integration.automatic_strategy import _nearest_scoped_barrier
        from src.production.g import FrozenZone,Obstacle,_first_obstacle
        # Both qualified obstacles have identical near edge. Method-label
        # sorting would pick density even though canonical G uses ID.
        density=(2.,"density","z-density",102.,103.)
        line=(2.,"trendline","a-line",102.,102.2)
        far=(3.,"channel","0-far",103.,103.4)
        nearest=_nearest_scoped_barrier([density,far,line])
        self.assertEqual(nearest,line)
        z=FrozenZone("support",99.,99.5,"support",3.5,0,"D1")
        obstacles=tuple(Obstacle(r[2],r[3],r[4],"resistance",None,r[1],True,1,True)
                        for r in (density,far,line))
        target,oid,gate,_=_first_obstacle(obstacles,z,"long",1,100.,1.,.1,True)
        self.assertTrue(gate);self.assertEqual(oid,nearest[2])
        self.assertAlmostEqual(target,nearest[3]-.1)
        with self.assertRaisesRegex(ValueError,"DUPLICATE_SCOPED_OBSTACLE_ID"):
            _nearest_scoped_barrier([line,line])
        self.assertIsNone(_nearest_scoped_barrier([]))

    def test_scoped_disposition_contract_distinguishes_empty_unknown_and_nearest(self):
        from src.production.integration.automatic_strategy import _finalize_scope_disposition
        # Decision-contract unit test, not a market or raw positive fixture.
        empty={"status":"BLOCKED","reasons":[]}
        _finalize_scope_disposition(empty,None)
        self.assertEqual(empty["scope_disposition"],"AUDITED_EMPTY_4ATR")
        self.assertFalse(empty["scoped_synthetic_barrier_verified"])
        unknown={"status":"BLOCKED","reasons":["RAW_GEOMETRY_UNIVERSE_INCOMPLETE"]}
        _finalize_scope_disposition(unknown,None)
        self.assertEqual(unknown["scope_disposition"],"UNRESOLVED_SCOPE")
        nearest={"status":"BLOCKED","reasons":[]}
        _finalize_scope_disposition(nearest,(1.,"density","fixture",101.,101.2))
        self.assertEqual(nearest["scope_disposition"],"AUDITED_NEAREST")
        self.assertTrue(nearest["scoped_synthetic_barrier_verified"])
        uncertain={"status":"BLOCKED","reasons":["NEARER_UNRESOLVED_CANDIDATE_OR_FUSION_INFLUENCE"]}
        _finalize_scope_disposition(uncertain,(1.,"density","fixture",101.,101.2))
        self.assertEqual(uncertain["scope_disposition"],"UNRESOLVED_SCOPE")
        self.assertFalse(uncertain["scoped_synthetic_barrier_verified"])

    def test_freeze_guard_rejects_rehashed_false_parent_and_tampered_receipt(self):
        # Negative boundary unit test only: forged assertions must be rejected
        # even if syntactically complete and rehashed. No actual audited pass.
        from dataclasses import dataclass,asdict
        from src.production.integration.automatic_strategy import _frozen_parent_receipt_matches
        from src.production.structure.fusion_audit import _hash
        @dataclass
        class Z:
            zone_id:str;zone_version:int;zone_lower:float;zone_upper:float;kind:str
            zone_stars:float;parent_zone_id:str|None;parent_stars:float|None
        zone=Z("child",1,100.,100.2,"support",3.,"parent",4.5)
        true_parent=Z("parent",1,99.9,100.3,"support",4.5,None,None)
        false_parent=Z("other",1,99.9,100.3,"support",4.5,None,None)
        signal=self.t;freeze=self.t-pd.Timedelta(days=1)
        args=dict(instrument_id="SYNTHETIC_TEST",execution_tf="D1",freeze=freeze,signal=signal,
            prefix_sha256="prefix",detector_snapshot_digest="snapshot",registry_scope="fixture-scope",expected_registry_version=1)
        fake={**{k:True for k in ("all_candidate_match_checks","exact_actual_candidate_match","exact_subset_zone_match",
            "exact_complete_fusion_zone_match","exact_complete_fusion_parent_match","complete_method_qualifications_verified",
            "complete_fusion_impact_closure_verified","exact_parent_rating_match","exact_full_reaction_ledger_match","exact_frozen_version_match",
            "signal_chronology_verified")},"instrument_id":"SYNTHETIC_TEST","execution_tf":"D1","freeze":str(freeze),
            "signal_start":str(signal),"prefix_sha256":"prefix","detector_snapshot_digest":"snapshot",
            "zone_id":"child","candidate_version":1,"candidate_geometry":(100.,100.2),"candidate_role":"support",
            "candidate_stars":3.,"candidate_zone_sha256":_hash(asdict(zone)),"parent_candidate_id":"other",
            "parent_candidate_version":1,"parent_geometry":(99.9,100.3),"parent_stars":4.5,"parent_zone_sha256":_hash(asdict(false_parent)),
            "actual_fusion_expected_sha256":"f","actual_fusion_actual_sha256":"f","review_sha256":"r",
            "full_fusion_proof_sha256":"s","full_fusion_scope":{"scope_zone_id":"child","complete_method_qualifications_verified":True,
            "complete_fusion_impact_closure_verified":True},"registry_batch_id":"batch","registry_scope":"fixture-scope","expected_registry_version":1,
            "registry_zone_version":1,"registry_zone_id":"z","registry_parent_id":"p","registry_parent_version":1,
            "formal_eligible":False,"obstacle_set_verified":False}
        fake["proof_sha256"]=_hash(fake)
        self.assertFalse(_frozen_parent_receipt_matches(fake,zone,true_parent,**args))
        self.assertFalse(_frozen_parent_receipt_matches(fake,zone,false_parent,**args))
        changed={**fake,"parent_candidate_id":"parent","parent_zone_sha256":_hash(asdict(true_parent))}
        self.assertFalse(_frozen_parent_receipt_matches(changed,zone,true_parent,**args))
        changed.pop("proof_sha256")
        changed["exact_subset_zone_match"]=False
        changed["exact_subset_parent_match"]=False
        changed["proof_sha256"]=_hash(changed)
        # Pure binding contract control ONLY, not a real freeze approval:
        # exact full-method receipt no longer depends on pure horizontal subset equality.
        self.assertTrue(_frozen_parent_receipt_matches(changed,zone,true_parent,**args))
        changed.pop("proof_sha256");changed["complete_fusion_impact_closure_verified"]=False
        changed["proof_sha256"]=_hash(changed)
        self.assertFalse(_frozen_parent_receipt_matches(changed,zone,true_parent,**args))
        changed.pop("proof_sha256");changed["complete_fusion_impact_closure_verified"]=True
        changed["exact_frozen_version_match"]=False;changed["proof_sha256"]=_hash(changed)
        self.assertFalse(_frozen_parent_receipt_matches(changed,zone,true_parent,**args))

    def test_minimum_scope_propogates_rating_parent_paths_and_ignores_only_proven_disconnected(self):
        from src.production.integration.automatic_strategy import _minimum_barrier_ledger
        # Synthetic decision-contract graph, not independently qualified market data.
        def row(geom,disp="UNKNOWN",role="unknown"):
            return {"geometry":geom,"disposition":disp,"current_role":role}
        rows={("D1","horizontal","near"):row((100.4,100.6),"VERIFIED_HORIZONTAL","resistance"),
              ("W1","horizontal","parent"):row((100.3,100.8),"VERIFIED_HORIZONTAL","resistance"),
              ("MN","impulse_origin","rating_far"):row((103.7,104.)),
              ("MN","horizontal","disconnected"):row((120.,121.)),
              ("D1","horizontal","opposite"):row((100.3,100.5),"VERIFIED_HORIZONTAL","support"),
              ("D1","gap","invalid"):row((100.3,100.5),"EXCLUDED_THIS_CUTOFF","resistance")}
        nodes={"exec":{"timeframe":"D1","role":"resistance","members":(("D1","near"),),"bounds":(100.4,100.6)},
               "week":{"timeframe":"W1","role":"resistance","members":(("W1","parent"),),"bounds":(100.3,100.8)},
               "month":{"timeframe":"MN","role":"resistance","members":(("MN","rating_far"),),"bounds":(103.7,104.)},
               "far":{"timeframe":"MN","role":"resistance","members":(("MN","disconnected"),),"bounds":(120.,121.)}}
        keyrole={(member,"resistance"):k for k,v in nodes.items() for member in v["members"]}
        graph={"nodes":nodes,"adjacency":{"week":("month",),"month":("week",)},"component_by_member_role":keyrole,
               "exclusions":{("D1","invalid"):"EXPLICIT_REVIEW"},"member_proofs":{}}
        ledger,edges=_minimum_barrier_ledger(rows,{},graph,needed="resistance",scope_lo=100.,scope_hi=101.,
            qualified_raw={("D1","horizontal","near"):{"fixture_target":True}},qualified_fused={},graph_complete=True)
        found={r["key"][2]:r for r in ledger}
        self.assertEqual(found["near"]["state"],"A");self.assertEqual(found["rating_far"]["state"],"D")
        self.assertIn("POSSIBLE_MN_W1_RATING",[x[1] for x in found["rating_far"]["influence_path"]])
        self.assertEqual(found["disconnected"]["state"],"C")
        self.assertEqual(found["opposite"]["state"],"B");self.assertEqual(found["invalid"]["state"],"B")
        blocked,_=_minimum_barrier_ledger(rows,{},graph,needed="resistance",scope_lo=100.,scope_hi=101.,
            qualified_raw={},qualified_fused={},graph_complete=False)
        self.assertEqual(next(x for x in blocked if x["key"][2]=="disconnected")["state"],"D")
        width_rows={("D1","impulse_origin","wide"):row((110.,115.))}
        width_graph={"nodes":{},"adjacency":{},"component_by_member_role":{},"member_proofs":{},
                     "exclusions":{("D1","wide"):"CH12_8_OVERWIDTH_EXCLUSION"}}
        wl,_=_minimum_barrier_ledger(width_rows,{},width_graph,needed="resistance",scope_lo=100.,scope_hi=101.,
            qualified_raw={},qualified_fused={},graph_complete=True)
        self.assertEqual(wl[0]["state"],"D")
        self.assertEqual(wl[0]["reason"],"OVERWIDTH_RAW_INFLUENCE_NOT_INDEPENDENTLY_CLOSED")

    def test_scoped_canonical_adapter_rejects_handmade_receipt_and_real_lane(self):
        from hashlib import sha256
        import json
        from test_production_g_adapter import make
        from src.production.integration.automatic_strategy import SyntheticScopedGReceipt
        from src.production.integration.g_adapter import run_g_adapter
        req=make()
        # Explicit negative issuance test; a caller cannot turn an incomplete
        # obstacle archive into an independently scoped plan with JSON flags.
        manifest=json.dumps({"lane":"SYNTHETIC_SCOPED_G_RULE_AUDIT_ONLY","relevant_d_count":0,
            "freeze_parent_verified":True,"scope_disposition":"AUDITED_NEAREST"})
        fake=SyntheticScopedGReceipt(manifest,sha256(manifest.encode()).hexdigest(),"caller_fabricated_marker")
        blocked=run_g_adapter(replace(req,obstacles=replace(req.obstacles,complete=False),synthetic_scoped_receipt=fake))
        self.assertIn("SYNTHETIC_SCOPED_PROOF_INVALID_OR_WRONG_LANE",blocked.reject_reasons)
        raw=run_g_adapter(replace(req,obstacles=replace(req.obstacles,complete=False)))
        self.assertIn("FIRST_OBSTACLE_UNIVERSE_INCOMPLETE",raw.reject_reasons)
        self.assertFalse(blocked.attempted);self.assertFalse(raw.attempted)

    def test_counterfactual_local_diagnostic_never_promotes_even_rehashed_claim(self):
        from src.production.integration.automatic_strategy import _validate_local_counterfactual_diagnostic
        from src.production.structure.fusion_audit import _hash
        args=dict(instrument_id="SYNTHETIC_TEST",cutoff=self.t,target_zone_id="z",
            prefix_sha256="p",review_sha256="r",detector_snapshot_digest="det",timeframe="W1",role="support")
        raw={"instrument_id":"SYNTHETIC_TEST","as_of":str(self.t),"target_zone_id":"z",
             "prefix_sha256":"p","review_sha256":"r","detector_snapshot_digest":"det","timeframe":"W1","role":"support",
             "full_scope_transitive_complete":False,"formal_C_qualified":False,"formal_eligible":False,"disposition":"D",
             "counterfactual_domain_complete":False,"budget_exhausted":False,"branches":[],"branch_count":0,
             "local_semantic_invariant":None}
        def seal(x):return {**x,"proof_sha256":_hash(x)}
        ok=_validate_local_counterfactual_diagnostic(seal(raw),**args)
        self.assertEqual(ok["disposition"],"D");self.assertFalse(ok["C_qualified"])
        self.assertTrue(ok["receipt_integrity"])
        for changed,reason in (
            ({"formal_C_qualified":True},"LOCAL_COUNTERFACTUAL_CANNOT_ASSERT_FULL_SCOPE_OR_C"),
            ({"full_scope_transitive_complete":True},"LOCAL_COUNTERFACTUAL_CANNOT_ASSERT_FULL_SCOPE_OR_C"),
            ({"local_semantic_invariant":True},"COUNTERFACTUAL_INVARIANCE_WITH_INCOMPLETE_DOMAIN"),
            ({"target_zone_id":"other"},"COUNTERFACTUAL_RECEIPT_SCOPE_MISMATCH"),
            ({"branch_count":1},"COUNTERFACTUAL_DOMAIN_OR_BRANCH_COUNT_INVALID")):
            r=_validate_local_counterfactual_diagnostic(seal({**raw,**changed}),**args)
            self.assertFalse(r["receipt_integrity"]);self.assertIn(reason,r["reasons"])
            self.assertEqual(r["disposition"],"D");self.assertFalse(r["C_qualified"])
        tampered=seal(raw);tampered["budget_exhausted"]=True
        result=_validate_local_counterfactual_diagnostic(tampered,**args)
        self.assertIn("COUNTERFACTUAL_RECEIPT_DIGEST_MISMATCH",result["reasons"])
