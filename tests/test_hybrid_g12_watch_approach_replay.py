import unittest
from copy import deepcopy
from collections import Counter
from tests.test_hybrid_current_kernel import TestKernel
from src.research_simplified.hybrid_current_kernel import _calculate_bound,_frame_digest
from src.research_simplified.hybrid_conditional_plan import build
from src.research_simplified.hybrid_math import digest

def reseal(d):
    o=d['stage_proof_ownership'];a=o['atoms']['g12_approach'][0]
    a['observation']=digest(a['observation_material'])
    o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})

class G12WatchApproachReplay(unittest.TestCase):
    def test_source_native_watch_matches_same_current_approach_gate(self):
        f=TestKernel().fixture();h=_frame_digest(f)[1]
        _,rows=_calculate_bound(f,'SYNTHETIC_G12_REF','SYNTHETIC_G12_REF','SYNTHETIC_FIXTURE','2024-12-01T00:00:00+00:00',
            h,synthetic=True,period='D1',return_private_details=True,tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        gs=[d for d in rows if d['strategy'] in ('G1','G2')]
        self.assertEqual(len(gs),10)
        self.assertEqual({d['strategy'] for d in gs},{'G1','G2'})
        for d in gs:
            good=build(d);self.assertTrue(good['provisional_watch_paths'])
            for field,value in [('current_bar_closed',[False]),('proximity_ATR',None),('projected_bounds',[1.,2.])]:
                bad=deepcopy(d);ev=bad['stage_proof_ownership']['atoms']['g12_approach'][0]['observation_material']['evidence']
                ev[field]=value;reseal(bad);out=build(bad)
                self.assertEqual(out['reason'],'G12_CURRENT_WATCH_BAR_OR_BUFFER_UNPROVED')
                self.assertFalse(out.get('provisional_watch_paths'))
                self.assertFalse(out.get('early_reference_target_scenarios'))
            bad=deepcopy(d);ev=bad['stage_proof_ownership']['atoms']['g12_approach'][0]['observation_material']['evidence']
            # Consistently reseal bar/close/reference, still on correct side,
            # but now too far for all three frozen proximity alternatives.
            lo,hi=bad['layout_geometry_bounds'];close=hi*2 if d['direction']=='long'else lo/2
            ev['current_bar'][0][1:]=[float(close).hex()]*4
            ev['approach_gate'].update(approach=True,adverse_close=False,current_bar_touches=False,atr_pass=True,percent_pass=True)
            bad['reference_current_close']=close;ref=bad['conditional_reference'];ref['reference_current_close']=close
            ref['prospective_layout']['reference_buffer_basis']['current_close']=close
            ev['prospective_reference']=ref['prospective_layout'];reseal(bad)
            out=build(bad);self.assertFalse(out.get('provisional_watch_paths'));self.assertFalse(out.get('early_reference_target_scenarios'))
        print('NATIVE_D1_G12_CURRENT_APPROACH',dict(Counter(d['strategy']for d in gs)),'RESEALED_REJECT',4*len(gs))

    def test_nested_d1_current_atr_not_prior_stop_atr(self):
        from tests.test_hybrid_nested_d1_dynamic import inputs,Context
        from src.indicators import compute_indicators
        f,h,k=inputs();ind=compute_indicators(f)
        self.assertNotEqual(float(ind.atr20.iloc[-1]),float(ind.atr20_prev.iloc[-1]))
        rows=Context(f,h,**k).score_approaches(tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        self.assertEqual(len(rows),20)
        for d in rows:
            ev=d['stage_proof_ownership']['atoms']['g12_approach'][0]['observation_material']['evidence']
            self.assertEqual(ev['proximity_ATR'],float(ind.atr20.iloc[-1]))
            self.assertEqual(ev['prospective_reference']['reference_buffer_basis']['atr_prior'],float(ind.atr20_prev.iloc[-1]))
            self.assertTrue(all(v['future_projection_must_be_rechecked'] for v in build(d)['provisional_watch_paths']))
            self.assertTrue(build(d)['provisional_watch_paths'])
            bad=deepcopy(d)
            bad['stage_proof_ownership']['atoms']['g12_approach'][0]['observation_material']['evidence']['proximity_ATR']=None
            reseal(bad);self.assertFalse(build(bad).get('provisional_watch_paths'))
        print('NESTED_D1_G12_CURRENT_ATR_PROOF',len(rows),'ABSENT_REJECT',len(rows))
