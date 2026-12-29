import unittest
from tests.test_hybrid_conditional_plan import fixture
from tests.test_hybrid_current_kernel import TestKernel
from src.research_simplified.hybrid_g12_prospective import prospective_layout
from src.research_simplified.hybrid_conditional_plan import build,known_local_obstacle
from src.research_simplified.hybrid_math import digest
from src.research_simplified import hybrid_current_kernel as k
class G12ReferenceTarget(unittest.TestCase):
    def unit(self,s):
        d=fixture('G1');long=s=='G1';direction='long'if long else'short';close=102. if long else 98.
        d.update(strategy=s,direction=direction,instrument_id='SYNTHETIC_G12_REF',origin_period='D1',execution_period='D1',
            current_market_label='2024-01-02T00:00:00+00:00',reference_current_close=close)
        p=prospective_layout(instrument=d['instrument_id'],period='D1',direction=direction,lower=99.,upper=101.,
            current_close=close,atr_prior=2.,tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        edge=104. if long else 96.
        known=known_local_obstacle(rows=[dict(identity='z',geometry=True,anchor=True,role_verified=True,
            role='resistance'if long else'support',method='horizontal',stars=3,lower=edge,upper=edge)],direction=direction,entry=close,atr=2.)
        d['conditional_reference']={'scope':'PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY','reference_current_close':close,
            'score_authority':False,'prospective_layout':p,'nearest_known_local_obstacle':known}
        o=d['stage_proof_ownership'];atom=o['atoms']['g12_approach'][0]
        atom['observation_material']['evidence']={'current_bar':[[d['current_market_label'],*[close.hex()]*4]],
            'approach_gate':{'approach':True,'adverse_close':False},'prospective_reference':p,'known_local_obstacle':known}
        atom['observation']=digest(atom['observation_material']);o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
        return d
    def test_early_both_directions_reference_rr(self):
        for s in ('G1','G2'):
            p=build(self.unit(s));r=p['early_reference_target_scenarios'];self.assertEqual(len(r),2)
            self.assertAlmostEqual(r[0]['known_subset_buffered_target'],103.9 if s=='G1'else 96.1)
            self.assertTrue(all(x['actual_stop'] is None and x['net_RR']is None for x in r))
            self.assertIsNone(p['reference_RR']);self.assertIsNone(p['effective_target'])
            print('FIXED_EARLY_UNIT',s,r)
    def test_tampered_reference_and_missing_edge_no_ratio(self):
        from copy import deepcopy
        d=self.unit('G1');d['conditional_reference']=deepcopy(d['conditional_reference']);d['conditional_reference']['prospective_layout']['reference_buffer_basis']['target_buffer']=.01
        self.assertNotIn('early_reference_target_scenarios',build(d))
        d=self.unit('G2');d['conditional_reference']['nearest_known_local_obstacle']=None
        self.assertNotIn('early_reference_target_scenarios',build(d))
    def test_existing_unmocked_d1_current_scan(self):
        f=TestKernel().fixture();_,h=k._frame_digest(f)
        a,rows=k._calculate_bound(f,'SYNTHETIC_G12_REF','SYNTHETIC_G12_REF','SYNTHETIC_FIXTURE','2024-12-01T00:00:00+00:00',
            h,synthetic=True,period='D1',return_private_details=True,tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        gs=[d for d in rows if d['strategy']in ('G1','G2')]
        self.assertEqual(len(gs),10)
        self.assertTrue(all(d['conditional_plan']['provisional_watch_paths'] for d in gs))
        self.assertTrue(all(d['formal_trade_eligible']is None and d['reference_RR']is None for d in gs))
        print('RAW_SYNTHETIC_G12',{'candidate_count':len(gs),'watch_paths':sum(len(d['conditional_plan']['provisional_watch_paths'])for d in gs),
            'scenarios':sum(len(d['conditional_plan'].get('early_reference_target_scenarios',[]))for d in gs),
            'first_scenario':next((x for d in gs for x in d['conditional_plan'].get('early_reference_target_scenarios',[])),None)})
