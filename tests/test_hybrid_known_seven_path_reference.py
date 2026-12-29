import unittest
import pandas as pd
from tests import test_hybrid_current_kernel as prior
from src.research_simplified.hybrid_current_kernel import _calculate_bound,_frame_digest
from src.research_simplified.hybrid_g3456_kernel import PrefixCache,Scope
from src.research_simplified.hybrid_nonhorizontal_roles import inventory_handoff
from src.research_simplified.hybrid_seven_obstacle_inventory import compile_inventory
from src.research_simplified.hybrid_known_seven_path_reference import calculate
from collections import Counter
class KnownSevenPaths(unittest.TestCase):
    def test_exact_fixed_raw_pa_and_owner_inventory(self):
        f=prior.TestKernel().fixture();f.index=pd.date_range('2024-01-01',periods=250,freq='4h',tz='UTC')
        f.iloc[-1]=[100.,100.3,97.,100.1,True]
        h=_frame_digest(f)[1];iid='SYNTHETIC_H4_PA_UNIT';capture='2024-03-01T00:00:00+00:00'
        cache=PrefixCache(f,Scope(iid,'SYNTHETIC_FIXTURE','H4',capture,h))
        a,rows=_calculate_bound(f,iid,iid,'SYNTHETIC_FIXTURE',capture,h,synthetic=True,period='H4',return_private_details=True,prefix_cache=cache,
            tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        _,roles=inventory_handoff(cache,synthetic=True,return_private_details=True)
        inv=compile_inventory(cache,roles,synthetic=True);results=[calculate(d,inv)for d in rows]
        paths=[v for r in results for v in r['paths']]
        self.assertEqual(len(rows),24);self.assertEqual(len(paths),96)
        self.assertTrue(all(r['global_first_obstacle']is None and r['net_RR']is None and r['score_authority']is False for r in results))
        self.assertEqual(a['strategy_results']['PA']['at_least70'],0)
        self.assertTrue(any(r['method']in ('trendline','channel')for r in inv['known_geometry']))
        with self.assertRaisesRegex(ValueError,'KNOWN_SEVEN_PATH_OWNER_BINDING'):calculate(rows[0],{**inv,'snapshot_id':'wrong'})
        bad={**inv,'known_geometry':[dict(inv['known_geometry'][0],role='both')]}
        with self.assertRaisesRegex(ValueError,'KNOWN_SEVEN_PATH_ROLE_BINDING'):calculate(rows[0],bad)
        gross=[v for v in paths if v['gross_scenario_RR']is not None]
        print('SEVEN_PATHS',len(rows),len(paths),Counter(v['status']for v in paths),Counter(v['nearest_known_raw_method']for v in gross),
              'gross_range',([min(v['gross_scenario_RR']for v in gross),max(v['gross_scenario_RR']for v in gross)]if gross else None))
    def test_exact_fixed_raw_g12_owner_layout(self):
        f=prior.TestKernel().fixture();h=_frame_digest(f)[1]
        iid='SYNTHETIC_G12_REF';capture='2024-12-01T00:00:00+00:00'
        cache=PrefixCache(f,Scope(iid,'SYNTHETIC_FIXTURE','D1',capture,h))
        _,rows=_calculate_bound(f,iid,iid,'SYNTHETIC_FIXTURE',capture,h,synthetic=True,period='D1',
          return_private_details=True,prefix_cache=cache,tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        _,roles=inventory_handoff(cache,synthetic=True,return_private_details=True)
        inv=compile_inventory(cache,roles,synthetic=True)
        rs=[calculate(d,inv)for d in rows if d['strategy']in ('G1','G2')]
        paths=[v for r in rs for v in r['paths']];gross=[v for v in paths if v['gross_scenario_RR']is not None]
        self.assertEqual(len(rs),10);self.assertEqual(len(paths),20)
        self.assertTrue(all(v['stop_basis']=='PROVISIONAL_EARLY_G12' for v in paths))
        self.assertTrue(all(r['global_first_obstacle']is None and r['formal_trade_eligible'] is None for r in rs))
        print('SEVEN_PATHS_G12',len(rs),len(paths),Counter(v['status']for v in paths),Counter(v['nearest_known_raw_method']for v in gross),
              'gross_range',([min(v['gross_scenario_RR']for v in gross),max(v['gross_scenario_RR']for v in gross)]if gross else None))
    def test_existing_g12_stage_control_with_mock_verified_dynamic_subset(self):
        from tests import test_hybrid_g12_reference_target_core as early
        from src.research_simplified.hybrid_conditional_plan import build
        for s in ('G1','G2'):
            d=early.G12ReferenceTarget().unit(s);d['conditional_plan']=build(d)
            # Explicit synthetic source handoff unit control, not detector proof.
            edge=104. if s=='G1'else 96.;role='resistance'if s=='G1'else'support'
            raw={'identity':'unit-line','method':'trendline','bounds':[edge,edge],'geometry':True,
                 'role_state':'EXACT_CURRENT_VALID_RAW_ROLE','proved_role':role}
            known={'identity':'unit-line','method':'trendline','bounds':[edge,edge],'role':role,'proof_id':'a'*64,
                   'role_scope':'CURRENT_CONDITIONAL_DYNAMIC_PROJECTION','formal':None}
            inv={'schema':'GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
                 'score_authority':False,'actual_global_first_obstacle_verified':False,'snapshot_id':d['snapshot_id'],
                 'instrument_id':d['instrument_id'],'period':'D1','current_market_label':d['current_market_label'],
                 'raw_geometry_in_memory':[raw],'known_geometry':[known],'source_frame_sha256':'fixed'}
            r=calculate(d,inv);self.assertEqual(len(r['paths']),2)
            with self.assertRaisesRegex(ValueError,'KNOWN_SEVEN_PATH_CAPTURE_FRAME_BINDING'):calculate(d,{**inv,'source_frame_sha256':'wrong'})
            self.assertTrue(all(v['nearest_known_raw_method']=='trendline' and v['gross_scenario_RR']>0 for v in r['paths']))
            self.assertTrue(all(v['known_subset_buffered_target']==(103.9 if s=='G1'else 96.1)for v in r['paths']))
            # Tie never skips to another edge or manufactures a target.
            tie={**inv,'raw_geometry_in_memory':[raw,{**raw,'identity':'unit-line-2'}],
                 'known_geometry':[known,{**known,'identity':'unit-line-2'}]}
            self.assertTrue(all(v['gross_scenario_RR'] is None for v in calculate(d,tie)['paths']))
            self.assertIsNone(r['global_first_obstacle'])
            print('SEVEN_G12_MOCK_DYNAMIC_CONTROL',s,[v['gross_scenario_RR']for v in r['paths']])
