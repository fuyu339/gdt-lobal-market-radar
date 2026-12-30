"""Current original event identity/assessment binding; no actual source grant."""
import unittest
from copy import deepcopy
from dataclasses import replace
import pandas as pd
from tests.test_historical_lifecycle_v2_gr_confirmed import inputs
from tests.test_historical_lifecycle_v2_gr import case as slot_case
from tests.test_g_verified_live_quote_path_1415 import case
from tests.test_pa_historical_lifecycle_bridge import fixture,entry_step
from src.production.g import replay_g
from src.production.integration.current_event_candidate_v2 import (
    _g_current_plan,_gr_binding,_gb_binding,_pa_active_paths,
    map_actual_gr_candidate,map_actual_gb_candidate,map_actual_pa_candidate)
from src.production.integration.historical_lifecycle_v2 import rehearse_gr_clean_confirmed_window
from src.production.integration.g_adapter import run_g_adapter
from src.production.integration.gb_lifecycle_phase_v2 import replay_phase_v2
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput
from src.production.integration.historical_inventory import _digest
from src.production.integration.formal_v2_transport import PreparedRequest
from src.production.integration.pa_adapter import evaluate_pa_adapter
from src.production.integration.pa_historical_lifecycle import birth_pa_paths

def asset(s,g):
    return {'instrument_id':s.instrument_id,'symbol':g.instrument,'quality_grade':'A','checks_passed':5,'required_execution':['D1']}

class TestCurrentEventCandidateV2(unittest.TestCase):
    def test_original_gr_current_assessment_then_sixth_terminal(self):
        for path in ('G1','G2'):
            s,e,ci,req=inputs(path)
            for n in (1,5):
                h=rehearse_gr_clean_confirmed_window(s,e,ci,req[:n]);q=req[n-1];r=run_g_adapter(q)
                self.assertEqual(h['status'],'CONFIRMED_CLEAN_WINDOW_REHEARSED')
                g,d=_g_current_plan(s,r,asset(s,r.events[path]),len(q.frame.bars)-1,synthetic=True)
                self.assertIs(d['eligible'],True)
                _gr_binding(s,h['event'],g,q.frame.bars.index[-1],len(q.frame.bars)-1)
                for field,value in (('event_id','tampered'),('confirmed_age',6),('last_bar_time',s.cutoff),('status','PATH_UNKNOWN')):
                    ev=deepcopy(h['event']);ev[field]=value
                    with self.assertRaisesRegex(ValueError,'LIFECYCLE_ID_OR_EXPIRY'):
                        _gr_binding(s,ev,g,q.frame.bars.index[-1],len(q.frame.bars)-1)
            h=rehearse_gr_clean_confirmed_window(s,e,ci,req);q=req[-1];r=run_g_adapter(q)
            self.assertEqual(h['event']['status'],'EXPIRED')
            with self.assertRaisesRegex(ValueError,'NATIVE_ACTIVE_LIFECYCLE'):
                _g_current_plan(s,r,asset(s,r.events[path]),len(q.frame.bars)-1,synthetic=True)
        print('ORIGINAL_G1_G2_CURRENT_FULL_ASSESSMENT_AND_CANONICAL_ID_THEN_SIXTH_REJECTED_SYNTHETIC_ONLY')

    def test_original_gb_current_and_technical_identity(self):
        for path in ('G3','G4'):
            req,base=case(path);f=req.frame.bars;q=req.quote;short=path=='G4';ref=q.quote.reference_price
            clean=(ref,ref+.02)if short else(ref-.02,ref)
            quotes=pd.DataFrame([clean,clean],columns=['bid','ask'],index=[q.reference_at,q.current_at])
            ar=QuoteArchiveInput(quotes,'G11','D1',q.quote.quote_source,'SYNTHETIC',f.index[base.confirmation_idx],req.cutoff,req.cutoff,True,True)
            tc=TimedCostInput(q.quote.cost_basis,q.cost_effective_at,req.cutoff,req.cutoff)
            req=replace(req,quote=replace(q,quote_archive=ar,timed_cost=tc,reference_bid=clean[0],reference_ask=clean[1],current_bid=clean[0],current_ask=clean[1]))
            r=run_g_adapter(req);g=r.events[path];s,*_=slot_case('G1'if path=='G3'else'G2')
            s=replace(s,snapshot_id=req.frame.snapshot_id,rule=path)
            s=replace(s,slot_id=_digest([s.method,s.instrument_id,s.snapshot_id,s.timeframe,s.cutoff,s.rules_hash,s.direction,s.rule,s.prior_as_of,s.zone_id,s.zone_version]))
            g,d=_g_current_plan(s,r,asset(s,g),len(f)-1,synthetic=True);self.assertIs(d['eligible'],True)
            phase=replay_phase_v2(f,req.zone.zone,req.obstacles.obstacles,instrument_id=s.instrument_id,instrument=g.instrument,timeframe=s.timeframe,tick_size=req.tick_size,
                                 path=path,expected_bar_ends=f.index,obstacles_complete=True)
            born=replay_g(f.iloc[:s.signal_idx+1],req.zone.zone,req.obstacles.obstacles,instrument=g.instrument,timeframe=s.timeframe,tick_size=req.tick_size,
                          obstacles_complete=True,history_complete=True)[path]
            _gb_binding(s,phase,g,born,len(f)-1)
            with self.assertRaisesRegex(ValueError,'FROZEN_GEOMETRY'):
                _gb_binding(s,phase,g,replace(born,target_obstacle='wrong'),len(f)-1)
            with self.assertRaisesRegex(ValueError,'STATE_UNVERIFIED'):
                _gb_binding(s,{**phase,'status':'EXPIRED'},g,born,len(f)-1)
        print('ORIGINAL_G3_G4_CURRENT_FULL_ASSESSMENT_AND_B_C_FROZEN_GEOMETRY_SYNTHETIC_ONLY')

    def test_original_pa_current_single_path_does_not_prove_signal_context(self):
        f,a,h,c,s=fixture();q=entry_step(f,c)
        r=evaluate_pa_adapter(q.frames,a,s.snapshot_id,s.signal_idx,s.direction,q.quote_context,h,as_of=q.known_at,
                              pattern_name=s.rule,synthetic_fixture=True,quote_archive=q.quote_archive,timed_cost=q.timed_cost)
        self.assertEqual(r['status'],'RUN')
        self.assertEqual(next(p for p in r['observed_plans'] if p['path_id']=='E2')['status'],'ELIGIBLE')
        b=birth_pa_paths(f,a,s,c,h,synthetic_fixture=True)
        born={e['frozen']['path_id']:e for e in b['births']}
        self.assertIn('E1',b['unmapped_paths'])
        with self.assertRaisesRegex(ValueError,'ACTIVE_OR_UNRESOLVED_SIBLING_NOT_MAPPED'):
            _pa_active_paths(r['observed_plans'],born,{'E2':(q,)})
        print('ORIGINAL_PA_E2_ELIGIBLE_BUT_E1_OR_OTHER_UNRESOLVED_SIBLING_NO_TYPED_SIGNAL_MAPPING')

    def test_synthetic_or_missing_actual_source_never_returns_candidate(self):
        s,e,ci,req=inputs('G1')
        p=PreparedRequest(None,{}, {},'G',request=req[0],synthetic=True)
        for method,extra in ((map_actual_gr_candidate,dict(prior_clock=None,signal_clock=None,confirmation_clocks=(),prepared_requests=(p,))),
                             (map_actual_gb_candidate,dict(phase_clocks={})),(map_actual_pa_candidate,dict(path_requests={}))):
            r=method(s,p,frames={},asset={},cutoff=req[0].cutoff,freshness_evidence=None,**extra)
            self.assertEqual(r['status'],'UNKNOWN');self.assertIsNone(r['candidate'])
            self.assertFalse(r['actual_current_event_verified']);self.assertFalse(r['live_inventory_ready'])
            self.assertFalse(r['formal_A_board_complete'])
        # A canonical shape, authentic typed request class and current clock
        # do not prove the owner-held actual registered freshness bytes.
        from tests.test_formal_obstacle_v2 import fixture as obstacle_fixture
        from src.production.data.pipeline import load_config
        from src.production.structure.formal_current_freshness import CurrentFreshnessEvidence
        from hashlib import sha256
        ff,_,h,ctx,ss=fixture()
        if "H4" not in ff:ff={**ff,"H4":ff["D1"].copy()}
        a=next(x for x in load_config()[0]['instruments'] if x['instrument_id']==ss.instrument_id)
        u=obstacle_fixture();root=replace(u.root,lane='ACTUAL_REVIEW_ONLY',instrument_id=ss.instrument_id,
             snapshot_id=ss.snapshot_id,market_as_of=ss.cutoff,rules_hash=ss.rules_hash)
        fake=PreparedRequest(replace(u,root=root),ff,a,'PA',signal_idx=ss.signal_idx,direction=ss.direction,
            context=ctx,historical=h,as_of=ff[ss.timeframe].index[-1],current_source_snapshot_id='unregistered')
        for evidence,reason in ((None,'INDEPENDENT_FRESHNESS_REQUIRED'),
                (CurrentFreshnessEvidence(b'{}',sha256(b'{}').hexdigest()),'ACTUAL_LATEST_MARKET_UNVERIFIED')):
            rr=map_actual_pa_candidate(ss,fake,frames=ff,asset=a,cutoff=fake.as_of,freshness_evidence=evidence,path_requests={})
            self.assertIn(reason,rr['reason']);self.assertIsNone(rr['candidate'])
            self.assertFalse(rr['actual_current_event_verified']);self.assertFalse(rr['formal_A_board_complete'])
        print('NO_SYNTHETIC_CURRENT_CANDIDATE_OR_INVENTORY_AUTHORITY_AND_UNREGISTERED_ACTUAL_FRESHNESS_REJECTED')
