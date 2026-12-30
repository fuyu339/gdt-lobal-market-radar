"""One true original synthetic current G path in full 30-bar slot scope."""
import unittest
from dataclasses import replace
import pandas as pd
from tests import test_current_inventory_contexts as base
from tests.test_formal_obstacle_v2 import rows,H
from tests.test_production_g_adapter import make
from test_production_g import gr_rows
from src.production.structure.formal_obstacle_v2 import Root,Universe,Member,_rows
from src.production.structure.formal_replay import _availability_digests
from src.production.integration.formal_v2_clock import V2VerifiedSnapshot,V2Zone
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.integration.historical_inventory_v2 import rehearse_v2_requirements
from src.production.pa import ObstacleEvidence
from src.production.g import FrozenZone,Obstacle
from src.production.integration.g_adapter import prefix_digest,run_g_adapter
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput
from src.production.integration.current_inventory_contexts import rehearse_v2_slot_coverage

def fixture():
    frames,asset,signal,_=base.fixture();asset={**asset,'instrument_id':'G11','quality_grade':'A','checks_passed':5}
    frames={k:f.copy() for k,f in frames.items()}
    for f in frames.values():f['instrument_id']='G11'
    f=frames['D1']
    for vals in (gr_rows()[46],[102.6,103.,102.4,102.8]):
        prior=f.index[-1];end=prior+pd.Timedelta(days=1);row=f.iloc[-1:].copy();row.index=pd.DatetimeIndex([end])
        row['bar_start']=prior;row['bar_end']=end;row['published_at']=end;row[['open','high','low','close']]=vals
        f=pd.concat([f,row])
    frames['D1']=f;cutoff=f.index[-1]+pd.Timedelta(hours=2);snaps={}
    for t in f.index[-32:]:
        cut=t.isoformat();old=(t-pd.Timedelta(days=1)).isoformat()
        prefix={k:v.loc[v.index<=t] for k,v in frames.items()}
        r=Root('fixture','G11','D1',cut,cut,cut,cut,'fixture-registry',H,
              tuple(historical_prefix_digests(prefix,t).items()),tuple(_availability_digests(prefix,t,t).items()),H)
        if t==signal-pd.Timedelta(days=1):
            m=(Member('origin',1,'horizontal','W1','support',True,old,old,cut,(99.5,100.),H,('origin-reaction',),4.),)
        elif t==signal:
            # D1 without a parent: complete obstacle only, no fresh MW A.
            m=(Member('target',1,'horizontal','D1','resistance',True,old,old,cut,(110.,110.4),H,('target-reaction',),4.),)
        else:m=()
        u=rows(Universe(r,(),m,(),()))
        zz=tuple(V2Zone(x.stable_id,x.version,x.period,x.role,*x.bounds,x.stars,True,x.created_at,x.confirmed_at,None,None,(x.method,)) for x in m)
        ob=tuple(ObstacleEvidence(id,*b,role,conf,cre,True,True,stars,'support_resistance' if kind=='horizontal' else kind)
                 for id,b,role,stars,kind,conf,cre in _rows(u))
        snaps['D1',cut]=V2VerifiedSnapshot(u,u.proof_digest,zz,ob,{},None,None)
    demand=rehearse_v2_requirements(frames,asset,snapshot_id='fixture',cutoff=cutoff,rules_hash=H,synthetic_snapshots=snaps)
    s=next(x for x in demand['slots'] if x.rule=='G1')
    obj=snaps[s.timeframe,s.prior_as_of];sig=snaps[s.timeframe,s.cutoff]
    z=FrozenZone.from_structure(obj.zones[0],f,frozen_idx=s.signal_idx-1,valid=True)
    obs=tuple(Obstacle(id,*b,role,stars,kind,True,int(f.index.searchsorted(max(pd.Timestamp(conf),pd.Timestamp(cre)),side='left')),True)
              for id,b,role,stars,kind,conf,cre in _rows(sig.universe))
    request=make();q=request.quote;reference=f.index[s.signal_idx+1]+pd.Timedelta(minutes=1);now=cutoff-pd.Timedelta(minutes=1)
    pair=(102.58,102.60)
    archive=QuoteArchiveInput(pd.DataFrame([pair,pair],columns=['bid','ask'],index=[reference,now]),'G11','D1',q.quote.quote_source,
         'SYNTHETIC',f.index[s.signal_idx+1],cutoff,cutoff,True,True)
    cost=TimedCostInput(q.quote.cost_basis,f.index[0],cutoff,cutoff)
    q=replace(q,quote=replace(q.quote,reference_idx=s.signal_idx+2,current_idx=len(f),reference_at_open=False),reference_at=reference,current_at=now,verified_at=cutoff,
        cost_verified_at=cutoff,cost_effective_at=f.index[0],cost_valid_through=cutoff,reference_bid=pair[0],reference_ask=pair[1],current_bid=pair[0],current_ask=pair[1],
        quote_archive=archive,timed_cost=cost)
    request=replace(request,frame=replace(request.frame,bars=f,snapshot_id='fixture',approved_as_of=cutoff),
        zone=replace(request.zone,zone=z,proof_id=obj.zone_proof_id(z.zone_id),as_of=f.index[s.signal_idx-1],max_input_bar_end=f.index[s.signal_idx-1],
                     prefix_sha256=prefix_digest(f,s.signal_idx-1),archived_at=f.index[s.signal_idx-1]),
        obstacles=replace(request.obstacles,obstacles=obs,signal_index=s.signal_idx,as_of=f.index[s.signal_idx],max_input_bar_end=f.index[s.signal_idx],
                          prefix_sha256=prefix_digest(f,s.signal_idx)),quote=q,cutoff=cutoff)
    return frames,asset,cutoff,snaps,s,request

class TestV2LocalCurrentPositive(unittest.TestCase):
    def test_current_candidate_set_from_full_original_synthetic_requirement_scope(self):
        frames,asset,cutoff,snaps,slot,req=fixture()
        orig=run_g_adapter(req);self.assertEqual(orig.status,'COMPLETE',orig.reject_reasons)
        self.assertTrue(orig.eligible)
        got=rehearse_v2_slot_coverage(frames,asset,snapshot_id='fixture',cutoff=cutoff,rules_hash=H,synthetic_snapshots=snaps,
                synthetic_gr_requests={slot.slot_id:(req,)})
        self.assertTrue(got['technical_slot_coverage_complete'],[(x['kind'],x['reason'])for x in got['rows']])
        self.assertEqual(got['current_slots'],1);loc=got['local_candidates']
        self.assertEqual(len(loc.g_candidates),1);self.assertEqual(loc.g_candidates[0].candidate_id,loc.active_event_ids[0])
        self.assertFalse(loc.actual_current_inventory_complete);self.assertFalse(loc.initial_active_seed_verified)
        missing=rehearse_v2_slot_coverage(frames,asset,snapshot_id='fixture',cutoff=cutoff,rules_hash=H,synthetic_snapshots=snaps)
        self.assertFalse(missing['technical_slot_coverage_complete']);self.assertNotIn('local_candidates',missing)
        print('FULL_30_CUTOFF_ORIGINAL_SYNTHETIC_SCOPE_CURRENT_TYPED_G_CANDIDATE_AND_NEGATIVES',got['required_slots'],got['no_birth_slots'],got['current_slots'])
