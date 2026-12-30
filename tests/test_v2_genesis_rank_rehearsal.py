"""Full original synthetic genesis, actual original math, private synthetic rank."""
from dataclasses import replace
import unittest
import pandas as pd
from tests.test_formal_genesis_seed_v2 import fixture as full_native_fixture
from tests.test_formal_obstacle_v2 import H,rows
from tests.test_production_g_adapter import make
from test_production_g import gr_rows,mirror
from test_production_cost_basis import sample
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

def fixture(path="G1"):
    assert path in ("G1","G2")
    short=path=="G2";direction="short" if short else "long"
    frames,asset,inception,_=full_native_fixture()
    market=pd.Timestamp('2022-02-04T00:00Z');cutoff=market+pd.Timedelta(hours=2)
    asset={**asset,'instrument_id':'G11','symbol':'XAU/USD','tick_size':.01,'required_execution':['D1'],
           'required_structure':['MN','W1','D1','H4'],'quality_grade':'A','checks_passed':5,'pool':'global','asset_class':'GOLD'}
    frames={tf:f.loc[f.index<=market].copy() for tf,f in frames.items()}
    for tf,f in frames.items():
        f['published_at']=f.index;f['instrument_id']='G11';f['timeframe']=tf;f['source_id']='SYNTHETIC_SOURCE'
        f['open']=100.;f['high']=101.;f['low']=99.;f['close']=100.
    f=frames['D1'];values=gr_rows()[:47]+[[102.6,103.,102.4,102.8]]
    if short:values=mirror(values)
    f.iloc[-len(values):,f.columns.get_indexer(['open','high','low','close'])]=values
    signal=pd.Timestamp('2022-02-02T00:00Z');snaps={}
    for t in f.index[f.index>=pd.Timestamp('2022-02-01T00:00Z')]:
        cut=t.isoformat();old=(t-pd.Timedelta(days=1)).isoformat();prefix={k:v.loc[v.index<=t] for k,v in frames.items()}
        r=Root('fixture','G11','D1',cut,cut,cut,cut,'fixture-registry',H,
              tuple(historical_prefix_digests(prefix,t).items()),tuple(_availability_digests(prefix,t,t).items()),H)
        if t==signal-pd.Timedelta(days=1):
            m=(Member('origin',1,'horizontal','W1','resistance' if short else 'support',True,old,old,cut,(100.,100.5) if short else (99.5,100.),H,('origin-reaction',),4.),)
        elif t==signal:
            m=(Member('target',1,'horizontal','D1','support' if short else 'resistance',True,old,old,cut,(89.6,90.) if short else (110.,110.4),H,('target-reaction',),4.),)
        else:m=()
        u=rows(Universe(r,(),m,(),()))
        zz=tuple(V2Zone(x.stable_id,x.version,x.period,x.role,*x.bounds,x.stars,True,x.created_at,x.confirmed_at,None,None,(x.method,)) for x in m)
        ob=tuple(ObstacleEvidence(id,*b,role,conf,cre,True,True,stars,'support_resistance' if kind=='horizontal' else kind)
                 for id,b,role,stars,kind,conf,cre in _rows(u))
        snaps['D1',cut]=V2VerifiedSnapshot(u,u.proof_digest,zz,ob,{},None,None)
    prior=snaps['D1',(signal-pd.Timedelta(days=1)).isoformat()];sig=snaps['D1',signal.isoformat()]
    pc=_snapshot_catalog(prior,rules_hash=H,synthetic=True);sc=_snapshot_catalog(sig,rules_hash=H,synthetic=True)
    i=int(f.index.get_loc(signal));s=_slot('G',asset,'D1',i,i,pc,sc,path,direction,pc.zones[0],'fixture',H)
    z=FrozenZone.from_structure(prior.zones[0],f,frozen_idx=i-1,valid=True)
    obs=tuple(Obstacle(id,*b,role,stars,kind,True,int(f.index.searchsorted(max(pd.Timestamp(conf),pd.Timestamp(cre)),side='left')),True)
              for id,b,role,stars,kind,conf,cre in _rows(sig.universe))
    request=make();q=request.quote;reference=f.index[i+1]+pd.Timedelta(minutes=1);now=cutoff-pd.Timedelta(minutes=1)
    if short:
        q=replace(q,side='bid',quote=replace(q.quote,quote_source='synthetic G2 quote',reference_price=97.4,current_price=97.4,
            cost_basis=sample(instrument_id='G11',direction='short',source='fixture verified costs')))
    pair=(97.4,97.42) if short else (102.58,102.60)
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
                          prefix_sha256=prefix_digest(f,i)),quote=q,cutoff=cutoff,path=path,
        environment={k:'down' for k in ('MN','W1','D1')} if short else request.environment)
    return frames,asset,inception,market,cutoff,snaps,s,request

class TestV2GenesisRankRehearsal(unittest.TestCase):
    def test_complete_synthetic_genesis_original_nonzero_rank_no_actual_source(self):
        f,a,start,market,c,clocks,s,q=fixture()
        r=rehearse_v2_genesis_rank(f,a,snapshot_id='fixture',cutoff=c,rules_hash=H,official_inception_at=start,
            market_as_of=market,synthetic_snapshots=clocks,synthetic_gr_requests={s.slot_id:(q,)})
        self.assertEqual(r['status'],'SYNTHETIC_GENESIS_ORIGINAL_ADAPTER_COMBINE_RANK_REHEARSED_ONLY',r)
        self.assertEqual(r['required_cutoffs'],3);self.assertGreaterEqual(r['required_slots'],2)
        self.assertEqual(r['required_slots'],r['known_slots'])
        self.assertEqual(r['synthetic_method_states']['g_status'],'ELIGIBLE')
        self.assertEqual(r['synthetic_ranking']['counts']['global_opportunities'],1)
        self.assertEqual(r['synthetic_ranking']['counts']['etf_opportunities'],0)
        p=r['synthetic_asset_decision']['display_plan'];self.assertEqual(p['path_id'],'G1')
        self.assertTrue(p['formal_path_rr_receipt_verified']);self.assertTrue(p['synthetic_fixture'])
        self.assertIsNone(p['formal_path_rr_evidence']['formal_net_RR'])
        self.assertIsNone(r['actual_evaluation']);self.assertIsNone(r['actual_ranking'])
        self.assertFalse(r['actual_current_inventory_complete']);self.assertFalse(r['formal_A_board_complete'])
        print('FULL_GENESIS_ORIGINAL_SYNTHETIC_G_POSITIVE_RANK',r['required_slots'],r['known_slots'],p['score'],p['formal_path_rr_evidence']['synthetic_net_RR'],r['synthetic_ranking']['counts'])

    def test_complete_synthetic_genesis_original_g2_nonzero_rank_no_actual_source(self):
        f,a,start,market,c,clocks,s,q=fixture('G2')
        r=rehearse_v2_genesis_rank(f,a,snapshot_id='fixture',cutoff=c,rules_hash=H,official_inception_at=start,
            market_as_of=market,synthetic_snapshots=clocks,synthetic_gr_requests={s.slot_id:(q,)})
        self.assertEqual(r['status'],'SYNTHETIC_GENESIS_ORIGINAL_ADAPTER_COMBINE_RANK_REHEARSED_ONLY',r)
        self.assertEqual(r['required_cutoffs'],3);self.assertEqual(r['required_slots'],2);self.assertEqual(r['known_slots'],2)
        self.assertEqual(r['synthetic_method_states']['g_status'],'ELIGIBLE')
        self.assertEqual(r['synthetic_ranking']['counts']['global_opportunities'],1)
        self.assertEqual(r['synthetic_ranking']['counts']['etf_opportunities'],0)
        p=r['synthetic_asset_decision']['display_plan'];self.assertEqual(p['path_id'],'G2')
        self.assertEqual(p['direction'],'short');self.assertTrue(p['formal_path_rr_receipt_verified'])
        self.assertTrue(p['synthetic_fixture']);self.assertIsNone(p['formal_path_rr_evidence']['formal_net_RR'])
        self.assertIsNone(r['actual_evaluation']);self.assertIsNone(r['actual_ranking'])
        self.assertFalse(r['actual_current_inventory_complete']);self.assertFalse(r['formal_A_board_complete'])
        print('FULL_GENESIS_ORIGINAL_SYNTHETIC_G2_POSITIVE_RANK',r['required_slots'],r['known_slots'],p['score'],p['formal_path_rr_evidence']['synthetic_net_RR'],r['synthetic_ranking']['counts'])
