"""Synthetic full inception -> original PA all-eight -> native rank."""
from dataclasses import replace
from unittest import TestCase
import pandas as pd
from tests.test_formal_genesis_seed_v2 import fixture as genesis_fixture
from tests.test_formal_obstacle_v2 import H,rows
from tests.test_production_pa_adapter import setup
from src.production.__main__ import rule_hash
from src.production.structure.formal_obstacle_v2 import Root,Universe,Member,_rows
from src.production.structure.formal_replay import _availability_digests
from src.production.integration.formal_v2_clock import V2VerifiedSnapshot,V2Zone
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.integration.historical_inventory_v2 import _snapshot_catalog
from src.production.integration.historical_inventory import _slot
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput
from src.production.integration.pa_genesis_synthetic import SyntheticPAContextInput,rehearse_synthetic_current_pa
from src.production.integration.current_v2_genesis_contexts import rehearse_v2_genesis_rank
from src.production.pa import ObstacleEvidence,EntryEvidence
from src.production.integration.pa_slot_resolution import PATHS


def fixture():
    f,_,start,_=genesis_fixture();_,asset,_,ctx,_,_=setup()
    market=pd.Timestamp('2022-02-02T00:00Z');c=market+pd.Timedelta(minutes=10);rules=rule_hash()
    f={tf:d.loc[d.index<=market].copy() for tf,d in f.items()}
    asset={**asset,'snapshot_id':'fixture','pool':'global','tick_size':.01,
           'required_structure':['MN','W1','D1','H4'],'periods':{tf:{'approved':True,'source_id':'synthetic_source'}for tf in f}}
    for tf,d in f.items():
        d['published_at']=d.index;d['instrument_id']='G04';d['source_id']='synthetic_source';d['timeframe']=tf
        d['open']=101.;d['high']=101.4;d['low']=100.6;d['close']=101.
    f['D1'].iloc[-4:,f['D1'].columns.get_indexer(['open','high','low','close'])]=[
      (101.2,101.3,101,101.2),(101,101.15,100.8,100.9),(100.8,101,100,100.6),(100.1,100.5,99,100.4)]
    clocks={}
    for t in f['D1'].index[f['D1'].index>=market-pd.Timedelta(days=1)]:
        cut=t.isoformat();old=(t-pd.Timedelta(days=1)).isoformat();prefix={k:v.loc[v.index<=t] for k,v in f.items()}
        root=Root('fixture','G04','D1',cut,cut,cut,cut,'fixture-registry',rules,
            tuple(historical_prefix_digests(prefix,t).items()),tuple(_availability_digests(prefix,t,t).items()),H)
        if t<market:
            members=(Member('origin',1,'horizontal','W1','support',True,old,old,cut,(99.6,100.),H,('origin-reaction',),4.5),)
        else:members=(Member('target',1,'horizontal','D1','resistance',True,old,old,cut,(102.6,102.8),H,('target-reaction',),4.),)
        u=rows(Universe(root,(),members,(),()))
        zz=tuple(V2Zone(x.stable_id,x.version,x.period,x.role,*x.bounds,x.stars,True,x.created_at,x.confirmed_at,None,None,(x.method,)) for x in members)
        ob=tuple(ObstacleEvidence(j,*b,role,conf,cre,True,True,stars,'support_resistance' if k=='horizontal' else k)
            for j,b,role,stars,k,conf,cre in _rows(u))
        clocks['D1',cut]=V2VerifiedSnapshot(u,u.proof_digest,zz,ob,{'MN':'up','W1':'up','D1':'up'},.5,True)
    p=clocks['D1',(market-pd.Timedelta(days=1)).isoformat()];s=clocks['D1',market.isoformat()]
    pc=_snapshot_catalog(p,rules_hash=rules,synthetic=True);sc=_snapshot_catalog(s,rules_hash=rules,synthetic=True)
    i=len(f['D1'])-1;slot=_slot('PA',asset,'D1',i,i,pc,sc,'PINBAR','long',pc.zones[0],'fixture',rules)
    ref=market+pd.Timedelta(minutes=2)
    quotes=pd.DataFrame({'bid':[100.13,100.13],'ask':[100.15,100.15]},index=[ref,c])
    q=QuoteArchiveInput(quotes,'G04','D1','synthetic_source','SYNTHETIC',market,c,c,True,True)
    tc=TimedCostInput(ctx.cost_basis,market,c,c)
    ctx=replace(ctx,analysis_cutoff=c,quote=replace(ctx.quote,buy=100.15,sell=100.13,observed_at=c),
        path_references={'E1':EntryEvidence(100.15,ref,'synthetic_source',True,True)})
    item=SyntheticPAContextInput(ctx,q,tc)
    return f,asset,start,market,c,rules,clocks,slot,item,p,s


class TestFullSyntheticGenesisPA(TestCase):
    def test_complete_original_positive_slot_native_genesis_rank(self):
        f,a,start,market,c,rules,clocks,slot,item,p,s=fixture()
        component=rehearse_synthetic_current_pa(slot,f,a,c,p,s,item)
        self.assertEqual(component['status'],'SYNTHETIC_PA_ALL_EIGHT_CURRENT_MAPPED',component)
        coverage=component['coverage'];self.assertEqual(set(coverage['paths']),PATHS)
        self.assertEqual(coverage['paths']['E1']['state'],'CURRENT')
        self.assertTrue(all(coverage['paths'][x]['state']=='WAIT_ENTRY' for x in ('E2','E5','E6','E7')))
        self.assertTrue(all(coverage['paths'][x]['state']=='INAPPLICABLE' for x in ('E3_BODY','E3_RANGE','E4')))
        self.assertFalse(component['actual_current_event_verified'])
        r=rehearse_v2_genesis_rank(f,a,snapshot_id='fixture',cutoff=c,rules_hash=rules,official_inception_at=start,
            market_as_of=market,synthetic_snapshots=clocks,synthetic_pa_inputs={slot.slot_id:item})
        self.assertEqual(r['status'],'SYNTHETIC_GENESIS_ORIGINAL_ADAPTER_COMBINE_RANK_REHEARSED_ONLY',r)
        self.assertEqual(r['required_cutoffs'],1);self.assertEqual(r['required_slots'],r['known_slots'])
        self.assertEqual(r['synthetic_method_states']['pa_status'],'ELIGIBLE')
        self.assertEqual(r['synthetic_ranking']['counts']['global_opportunities'],1)
        self.assertEqual(r['synthetic_ranking']['counts']['etf_opportunities'],0)
        d=r['synthetic_asset_decision']['display_plan'];self.assertEqual(d['path_id'],'E1')
        self.assertTrue(d['formal_path_rr_receipt_verified']);self.assertIsNone(d['formal_path_rr_evidence']['formal_net_RR'])
        self.assertIsNone(r['actual_evaluation']);self.assertFalse(r['actual_current_inventory_complete'])
        print('FULL_GENESIS_SYNTHETIC_PA_ORIGINAL_RANK',r['required_slots'],r['known_slots'],d['score'],
            d['formal_path_rr_evidence']['synthetic_net_RR'],r['synthetic_ranking']['counts'])

    def test_prior_quote_touches_waiting_sibling_not_silently_ignored(self):
        f,a,start,market,c,rules,clocks,slot,item,p,s=fixture()
        q=item.quote_archive.quotes.copy();q.loc[market+pd.Timedelta(minutes=4)]=[100.78,100.80];q=q.sort_index()
        # Complete archive shows E2 crossed then returned, but no E2
        # original execution proof. It cannot be relabeled WAIT.
        bad=replace(item,quote_archive=replace(item.quote_archive,quotes=q))
        component=rehearse_synthetic_current_pa(slot,f,a,c,p,s,bad)
        self.assertEqual(component['status'],'UNKNOWN',component)
        self.assertIn('ALL_EIGHT',component['reason'])
