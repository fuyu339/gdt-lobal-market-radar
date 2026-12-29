import unittest
from copy import deepcopy
import pandas as pd
from src.research_simplified.hybrid_current_kernel import _calculate_bound,_frame_digest
from src.research_simplified.hybrid_g3456_kernel import PrefixCache,Scope
from src.research_simplified.hybrid_stage_score_v12 import assess_detail
from src.research_simplified.hybrid_conditional_plan import build
from src.research_simplified.hybrid_math import digest
from tests.test_hybrid_current_kernel import TestKernel
from tests.test_hybrid_stage_score_v12 import atom

class PaProtectionReplay(unittest.TestCase):
    def test_existing_fixed_h4_role_protection_and_tamper(self):
        f=TestKernel().fixture();f.index=pd.date_range('2024-01-01',periods=250,freq='4h',tz='UTC')
        f.iloc[-1]=[100.,100.3,97.,100.1,True]
        h=_frame_digest(f)[1];iid='SYNTHETIC_H4_PA_UNIT';cap='2024-03-01T00:00:00+00:00';src='SYNTHETIC_FIXTURE'
        _,rows=_calculate_bound(f,iid,iid,src,cap,h,synthetic=True,period='H4',return_private_details=True,
                prefix_cache=PrefixCache(f,Scope(iid,src,'H4',cap,h)),tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        self.assertEqual(len(rows),24)
        for d in rows:
            a=atom(assess_detail(d),'protection_valid')
            self.assertGreater(a['lower'],0,(d['position_type'],a['basis']))
            self.assertEqual(len(build(d)['reference_entry_paths']),4)
            # Resealing both the detail and its exact same-owner proof must
            # never create a tighter, unsupported conditional stop or RR.
            bad=deepcopy(d);o=bad['stage_proof_ownership'];t=o['atoms']['protection_valid'][0]
            stop=d['conditional_model_protection']+(.01 if d['direction']=='long' else -.01)
            for ref in (t['observation_material']['evidence'],bad['conditional_reference']):
                ref['conditional_model_protection']=stop;ref['nominal_risk_distance']=abs(d['reference_current_close']-stop)
            bad['conditional_model_protection']=stop
            t['observation']=digest(t['observation_material']);o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
            self.assertEqual(atom(assess_detail(bad),'protection_valid')['lower'],0)
            invalid=build(bad)
            self.assertEqual(invalid['reference_entry_paths'],[])
            self.assertIsNone(invalid['conditional_model_protection'])
            self.assertIsNone(invalid['conditional_risk_distance_range'])
            self.assertNotIn('conditional_local_target_scenarios',invalid)
            self.assertNotIn('conditional_pa_oco_observations',invalid)
            self.assertNotIn('conditional_pa_e4_reference',invalid)
            for field,value in [('conditional_model_protection',d['conditional_model_protection']+.01),('nominal_risk_distance',.01),('protective_structure_edge',99.)]:
                bad=deepcopy(d);o=bad['stage_proof_ownership'];t=o['atoms']['protection_valid'][0]
                t['observation_material']['evidence'][field]=value;bad['conditional_reference'][field]=value
                t['observation']=digest(t['observation_material']);o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
                x=atom(assess_detail(bad),'protection_valid')
                self.assertEqual((x['state'],x['lower']),('UNKNOWN',0))
            bad=deepcopy(d);o=bad['stage_proof_ownership'];t=o['atoms']['pa_standard_shape'][0]
            t['observation_material']['evidence'].pop('signal_closed')
            t['observation']=digest(t['observation_material']);o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
            self.assertEqual(atom(assess_detail(bad),'protection_valid')['lower'],0)
            self.assertIsNone(d['formal_trade_eligible']);self.assertIsNone(d['reference_RR'])

        # The existing signal and stop arithmetic remain unchanged, but
        # a resealed support above the bullish close contradicts A+B.
        # A pattern alone cannot produce protection or executable paths.
        d=next(d for d in rows if d['direction']=='long' and d['protective_structure_edge']==97.)
        bad=deepcopy(d);own=bad['stage_proof_ownership']
        bounds=[101.,102.]
        bad['layout_geometry_bounds']=bounds
        shape=own['atoms']['pa_standard_shape'][0]
        material=shape['observation_material'];sig=material['evidence']
        sig['signal_projected_bounds']=[dict(q,bounds=bounds) if isinstance(q,dict) else bounds
                                        for q in sig['signal_projected_bounds']]
        shape['observation']=digest(material)
        prot=own['atoms']['protection_valid'][0]
        for q in (prot['observation_material']['evidence'],bad['conditional_reference']):
            q['layout_bounds']=bounds
        prot['observation']=digest(prot['observation_material'])
        own['ownership_sha256']=digest({k:v for k,v in own.items()if k!='ownership_sha256'})
        self.assertEqual(atom(assess_detail(bad),'protection_valid')['lower'],0)
        self.assertEqual(build(bad)['reference_entry_paths'],[])

        print('PA_EXACT_H4_PROTECTION_PLAN_CANDIDATES',len(rows),'legitimate_paths',len(rows)*4,'resealed_tighter_stop_blocked',len(rows))
