"""Frozen original V2 slot scope and prior-seed fail-closed behavior."""
import unittest
from dataclasses import replace
from types import SimpleNamespace
import pandas as pd
from tests.test_formal_obstacle_v2 import rows,H
from test_production_g import gr_rows
from src.production.structure.formal_obstacle_v2 import Root,Universe,Member,PERIODS,_rows
from src.production.structure.formal_replay import _availability_digests
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.integration.formal_v2_clock import V2VerifiedSnapshot,V2Zone
from src.production.pa import ObstacleEvidence
from src.production.integration.current_inventory_contexts import rehearse_v2_slot_coverage,audit_actual_v2_slot_coverage,build_verified_current_contexts
from src.production.lifecycle.formal_current_inventory_state import SCHEMA,ACTUAL,digest

def fixture():
    a={'instrument_id':'SYNTHETIC_SCOPE','symbol':'XAU/USD','tick_size':.01,'required_execution':['D1'],'required_structure':['MN','W1','D1','H4']}
    end=pd.Timestamp('2026-01-01T00:00Z');frames={}
    for tf,(freq,n) in {'MN':('MS',40),'W1':('7D',80),'D1':('D',100),'H4':('4h',400)}.items():
        ix=pd.date_range(end=end,periods=n,freq=freq);st=ix-pd.tseries.frequencies.to_offset(freq)
        frames[tf]=pd.DataFrame({'bar_start':st,'bar_end':ix,'published_at':ix,'open':100.,'high':101.,'low':99.,'close':100.,
              'is_closed':1,'instrument_id':a['instrument_id'],'source_id':'SYNTHETIC_SOURCE','timeframe':tf},index=ix)
    f=frames['D1'];g=gr_rows()[:46];f.iloc[-len(g):,f.columns.get_indexer(['open','high','low','close'])]=g
    sc={}
    for j,t in enumerate(f.index[-32:]):
        cut=t.isoformat();old=(t-pd.Timedelta(days=1)).isoformat();prefix={k:v.loc[v.index<=t] for k,v in frames.items()}
        r=Root('fixture',a['instrument_id'],'D1',cut,cut,cut,cut,'fixture-registry',H,
             tuple(historical_prefix_digests(prefix,t).items()),tuple(_availability_digests(prefix,t,t).items()),H)
        if j==30:
            m=(Member('origin',1,'horizontal','W1','support',True,old,old,cut,(99.5,100.),H,('origin-reaction',),4.),)
        elif j==31:
            m=(Member('target',1,'horizontal','W1','resistance',True,old,old,cut,(110.,110.4),H,('target-reaction',),4.),)
        else:m=()
        u=rows(Universe(r,(),m,(),()))
        zz=tuple(V2Zone(x.stable_id,x.version,x.period,x.role,*x.bounds,x.stars,True,x.created_at,x.confirmed_at,None,None,(x.method,)) for x in m)
        obs=tuple(ObstacleEvidence(id,*b,role,conf,cre,True,True,stars,'support_resistance' if kind=='horizontal' else kind)
                  for id,b,role,stars,kind,conf,cre in _rows(u))
        sc['D1',cut]=V2VerifiedSnapshot(u,u.proof_digest,zz,obs,{},None,None)
    return frames,a,end,sc

class TestCurrentInventoryContexts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.frames,cls.asset,cls.cutoff,cls.clocks=fixture()
    def test_complete_local_synthetic_slots_from_original_rules_no_actual_seed(self):
        r=rehearse_v2_slot_coverage(self.frames,self.asset,snapshot_id='fixture',cutoff=self.cutoff,rules_hash=H,synthetic_snapshots=self.clocks)
        self.assertEqual(r['status'],'SYNTHETIC_SLOT_COVERAGE_REHEARSED_ONLY',r)
        self.assertTrue(r['technical_slot_coverage_complete']);self.assertGreater(r['no_birth_slots'],0)
        self.assertEqual(r['pending_slots'],1);self.assertEqual(r['required_slots'],r['known_slots'])
        self.assertFalse(r['actual_source_verified']);self.assertFalse(r['initial_active_seed_verified'])
        self.assertFalse(r['live_inventory_ready']);self.assertFalse(r['formal_A_board_complete'])
        self.assertTrue(all(x['candidate'] is None for x in r['rows']))
        print('ORIGINAL_NONEMPTY_SYNTHETIC_COMPLETE_LOCAL_SLOT_POSITIVE_AND_NEGATIVES',r['required_slots'],r['no_birth_slots'],r['pending_slots'])

    def test_missing_cutoff_or_actual_source_no_complete_coverage(self):
        clocks=dict(self.clocks);clocks.pop(next(iter(clocks)))
        r=rehearse_v2_slot_coverage(self.frames,self.asset,snapshot_id='fixture',cutoff=self.cutoff,rules_hash=H,synthetic_snapshots=clocks)
        self.assertEqual(r['status'],'NOT_RUN');self.assertFalse(r['technical_slot_coverage_complete'])
        a=audit_actual_v2_slot_coverage(self.frames,self.asset,snapshot_id='fixture',cutoff=self.cutoff,rules_hash=H,catalog_clocks=self.clocks)
        self.assertEqual(a['status'],'NOT_RUN');self.assertFalse(a['technical_slot_coverage_complete'])
        self.assertFalse(a['formal_A_board_complete'])

    def test_prior_checkpoint_reference_never_current_authority(self):
        g=SimpleNamespace(snapshot_id='fixture',rules_hash=H)
        args=dict(asset=self.asset,frames=self.frames,analysis_at=self.cutoff)
        with self.assertRaisesRegex(ValueError,'COMPLETE_PRIOR_V2_ACTIVE_SEED_REDERIVATION_UNAVAILABLE'):
            build_verified_current_contexts(g,{'requirements_verified':True},**args)
        p={'schema':SCHEMA,'lane':ACTUAL,'instrument_id':self.asset['instrument_id'],'rules_hash':H,
           'decision_at':(self.cutoff-pd.Timedelta(days=1)).isoformat(),'events':{}}
        ref={'status':'FORMAL_STATE_PRIOR_CHECKPOINT_NEEDS_INDEPENDENT_REPLAY','current_verified':False,'payload':p,'payload_sha256':digest(p)}
        with self.assertRaisesRegex(ValueError,'PRIOR_SEED_REFERENCE_SCOPE_OR_HASH_INVALID'):
            build_verified_current_contexts(g,{'requirements_verified':True},prior_seed_reference=ref,**args)
        for bad in ({**ref,'current_verified':True},{**ref,'payload_sha256':'forged'}):
            with self.assertRaisesRegex(ValueError,'PRIOR_SEED_REFERENCE'):
                build_verified_current_contexts(g,{'requirements_verified':True},prior_seed_reference=bad,**args)
        print('PRIOR_CHECKPOINT_REFERENCE_INTEGRITY_IS_NOT_ACTUAL_INVENTORY_AUTHORITY')
