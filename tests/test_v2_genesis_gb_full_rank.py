"""Original G3/G4 native typed quote/cost + full synthetic genesis rank."""
from dataclasses import replace
import unittest
import pandas as pd
from tests.test_formal_genesis_seed_v2 import fixture as full_native_fixture
from tests.test_formal_obstacle_v2 import H,rows
from tests.test_g_verified_live_quote_path_1415 import case
from test_production_g import gb_rows,mirror
from src.production.structure.formal_obstacle_v2 import Root,Universe,Member,_rows
from src.production.structure.formal_replay import _availability_digests
from src.production.integration.formal_v2_clock import V2VerifiedSnapshot,V2Zone
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.integration.historical_inventory_v2 import _snapshot_catalog
from src.production.integration.historical_inventory import _slot
from src.production.pa import ObstacleEvidence
from src.production.g import FrozenZone,Obstacle
from src.production.integration.g_adapter import prefix_digest
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput
from src.production.integration.current_v2_genesis_contexts import rehearse_v2_genesis_rank

def fixture(path):
    frames,asset,inception,_=full_native_fixture()
    market=pd.Timestamp('2022-02-04T00:00Z');cutoff=market+pd.Timedelta(hours=2);short=path=='G4'
    asset={**asset,'instrument_id':'G11','symbol':'XAU/USD','tick_size':.01,'required_execution':['D1'],
           'required_structure':['MN','W1','D1','H4'],'quality_grade':'A','checks_passed':5,'pool':'global','asset_class':'GOLD'}
    frames={tf:f.loc[f.index<=market].copy() for tf,f in frames.items()}
    for tf,f in frames.items():
        f['published_at']=f.index;f['instrument_id']='G11';f['timeframe']=tf;f['source_id']='SYNTHETIC_SOURCE'
        f['open']=100.;f['high']=101.;f['low']=99.;f['close']=100.
    f=frames['D1'];values=gb_rows()+[[102.6,103.,102.4,102.8]]
    if short:values=mirror(values)
    f.iloc[-len(values):,f.columns.get_indexer(['open','high','low','close'])]=values
    signal=pd.Timestamp('2022-02-02T00:00Z');snaps={}
    original='support' if short else 'resistance';bounds=(100.,100.5) if short else (99.5,100.)
    target_role='support' if short else 'resistance';target_bounds=(89.6,90.) if short else (110.,110.4)
    for t in f.index[f.index>=pd.Timestamp('2022-02-01T00:00Z')]:
        cut=t.isoformat();old=(t-pd.Timedelta(days=1)).isoformat();prefix={k:v.loc[v.index<=t] for k,v in frames.items()}
        r=Root('fixture','G11','D1',cut,cut,cut,cut,'fixture-registry',H,
              tuple(historical_prefix_digests(prefix,t).items()),tuple(_availability_digests(prefix,t,t).items()),H)
        if t==signal-pd.Timedelta(days=1):
            m=(Member('origin',1,'horizontal','W1',original,True,old,old,cut,bounds,H,('origin-reaction',),4.),)
        elif t==signal:
            m=(Member('target',1,'horizontal','D1',target_role,True,old,old,cut,target_bounds,H,('target-reaction',),4.),)
        else:m=()
        u=rows(Universe(r,(),m,(),()))
        zz=tuple(V2Zone(x.stable_id,x.version,x.period,x.role,*x.bounds,x.stars,True,x.created_at,x.confirmed_at,None,None,(x.method,)) for x in m)
        ob=tuple(ObstacleEvidence(id,*b,role,conf,cre,True,True,stars,'support_resistance' if kind=='horizontal' else kind)
                 for id,b,role,stars,kind,conf,cre in _rows(u))
        snaps['D1',cut]=V2VerifiedSnapshot(u,u.proof_digest,zz,ob,{},None,None)
    prior=snaps['D1',(signal-pd.Timedelta(days=1)).isoformat()];sig=snaps['D1',signal.isoformat()]
    pc=_snapshot_catalog(prior,rules_hash=H,synthetic=True);sc=_snapshot_catalog(sig,rules_hash=H,synthetic=True)
    i=int(f.index.get_loc(signal));s=_slot('G',asset,'D1',i,i,pc,sc,path,'short' if short else 'long',pc.zones[0],'fixture',H)
    z=FrozenZone.from_structure(prior.zones[0],f,frozen_idx=i-1,valid=True)
    obs=tuple(Obstacle(id,*b,role,stars,kind,True,int(f.index.searchsorted(max(pd.Timestamp(conf),pd.Timestamp(cre)),side='left')),True)
              for id,b,role,stars,kind,conf,cre in _rows(sig.universe))
    request,_=case(path);q=request.quote;reference=f.index[i+1]+pd.Timedelta(minutes=1);now=cutoff-pd.Timedelta(minutes=1)
    ref=q.quote.reference_price;pair=(ref,ref+.02) if short else (ref-.02,ref)
    archive=QuoteArchiveInput(pd.DataFrame([pair,pair],columns=['bid','ask'],index=[reference,now]),'G11','D1',q.quote.quote_source,
         'SYNTHETIC',f.index[i+1],cutoff,cutoff,True,True)
    cost=TimedCostInput(q.quote.cost_basis,f.index[0],cutoff,cutoff)
    q=replace(q,quote=replace(q.quote,reference_idx=i+2,current_idx=len(f),reference_at_open=False),reference_at=reference,current_at=now,verified_at=cutoff,
        cost_verified_at=cutoff,cost_effective_at=f.index[0],cost_valid_through=cutoff,reference_bid=pair[0],reference_ask=pair[1],current_bid=pair[0],current_ask=pair[1],
        quote_archive=archive,timed_cost=cost)
    request=replace(request,frame=replace(request.frame,bars=f,snapshot_id='fixture',approved_as_of=cutoff),
        zone=replace(request.zone,zone=z,proof_id=prior.zone_proof_id(z.zone_id),as_of=f.index[i-1],max_input_bar_end=f.index[i-1],
                     prefix_sha256=prefix_digest(f,i-1),archived_at=f.index[i-1]),
        obstacles=replace(request.obstacles,obstacles=obs,signal_index=i,as_of=f.index[i],max_input_bar_end=f.index[i],
                          prefix_sha256=prefix_digest(f,i)),quote=q,cutoff=cutoff)
    return frames,asset,inception,market,cutoff,snaps,s,request

def run(inputs,requests):
    f,a,start,market,c,clocks,s,q=inputs
    return rehearse_v2_genesis_rank(f,a,snapshot_id='fixture',cutoff=c,rules_hash=H,official_inception_at=start,
        market_as_of=market,synthetic_snapshots=clocks,synthetic_gb_requests=requests)

class TestV2GenesisGB(unittest.TestCase):
    def test_full_original_g3_g4_nonzero_rank(self):
        for path in ('G3','G4'):
            inp=fixture(path);s,q=inp[-2:]
            r=run(inp,{s.slot_id:(q,)})
            self.assertEqual(r['status'],'SYNTHETIC_GENESIS_ORIGINAL_ADAPTER_COMBINE_RANK_REHEARSED_ONLY',r)
            self.assertEqual(r['required_slots'],r['known_slots'])
            self.assertEqual(r['synthetic_method_states']['g_status'],'ELIGIBLE')
            self.assertEqual(r['synthetic_ranking']['counts']['global_opportunities'],1)
            p=r['synthetic_asset_decision']['display_plan'];self.assertEqual(p['path_id'],path)
            self.assertTrue(p['formal_path_rr_receipt_verified']);self.assertTrue(p['synthetic_fixture'])
            self.assertIsNone(p['formal_path_rr_evidence']['formal_net_RR'])
            self.assertIsNone(r['actual_evaluation']);self.assertIsNone(r['actual_ranking'])
            self.assertFalse(r['actual_current_inventory_complete']);self.assertFalse(r['formal_A_board_complete'])
            print('FULL_GENESIS_GB_SYNTHETIC',path,r['required_slots'],r['known_slots'],p['score'],p['formal_path_rr_evidence']['synthetic_net_RR'])
    def test_missing_or_wrong_quote_component_cannot_rank(self):
        inp=fixture('G3');s,q=inp[-2:]
        for supplied in ({},{'other':(q,)},{s.slot_id:(replace(q,quote=replace(q.quote,timed_cost=None)),)}):
            r=run(inp,supplied)
            self.assertNotEqual(r['status'],'SYNTHETIC_GENESIS_ORIGINAL_ADAPTER_COMBINE_RANK_REHEARSED_ONLY')
            self.assertFalse(r.get('formal_A_board_complete',False));self.assertIsNone(r.get('actual_ranking'))
