"""Fixed existing PA waveform, exact synthetic child encoding and phase proof.

The positive case is the price sequence already pinned by
TestKernel.test_h4_pa_shape_current_only, without adjusting its waveform
to obtain a nested candidate. This is only synthetic engineering coverage.
"""
import unittest
import pandas as pd
from tests import test_hybrid_current_kernel as fixed
from tests import test_hybrid_nested_d1_dynamic as nested
from src.research_simplified.hybrid_nested_d1_dynamic import Context
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_g3456_kernel import Scope
from src.research_simplified.hybrid_stage_score_v12 import assess_detail
from src.research_simplified.hybrid_nonhorizontal_roles import inventory_handoff
from src.research_simplified.hybrid_seven_obstacle_inventory import compile_inventory
from src.research_simplified.hybrid_known_seven_path_reference import calculate


def fixed_pa_inputs():
    f=fixed.TestKernel().fixture()
    # Exact existing fixed H4 PA unit-case final row; no new price tuning.
    f.iloc[-1]=[100.,100.3,97.,100.1,True]
    rows=[]
    for v in f.itertuples():
        rows.append((v.open,v.high,v.low,v.close,True))
        rows.extend([(v.close,v.close,v.close,v.close,True)]*5)
    h=pd.DataFrame(rows,index=pd.date_range(f.index[0],periods=len(rows),freq='4h',tz='UTC'),columns=f.columns)
    cap='2024-12-01T00:00:00+00:00'
    s=Scope('SYNTHETIC_FIXED_H4_PA_WAVEFORM_D1_ENCODING','SYNTHETIC_FIXTURE','D1',cap,_frame_digest(f)[1])
    return f,h,dict(scope=s,finer_sha=_frame_digest(h)[1],captured_at=cap,synthetic=True)


class TestNestedPA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f,h,k=fixed_pa_inputs()
        cls.ctx=Context(f,h,**k)

    def test_fixed_existing_pa_shape_ownership_and_reference_paths(self):
        c=self.ctx
        rows=c.score_pa(tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        self.assertEqual(len(rows),11)
        self.assertEqual(sum(d['position_type']=='trendline'for d in rows),6)
        self.assertEqual(sum(d['position_type']=='channel'for d in rows),5)
        self.assertEqual(len({d['candidate_id']for d in rows}),11)
        score=[assess_detail(d)for d in rows]
        self.assertEqual({v['score_lower']for v in score},{65.6})
        self.assertFalse(any(v['display_eligible']for v in score))
        _,hand=inventory_handoff(c.cache,synthetic=True,return_private_details=True)
        inv=compile_inventory(c.cache,hand,synthetic=True,nested_d1_context=c)
        paths=[p for d in rows for p in calculate(d,inv)['paths']]
        self.assertEqual(len(paths),44)
        self.assertTrue(all(p['gross_scenario_RR'] is None for p in paths))
        for d in rows:
            self.assertEqual(d['phase'],'STANDARD_SHAPE_OBSERVED')
            self.assertEqual(d['pattern'],'PINBAR')
            self.assertEqual(d['score_lower'],48.)
            self.assertEqual(d['M5'],'LOCKED')
            self.assertEqual(d['lane'],'SYNTHETIC_ONLY')
            self.assertEqual(d['display_threshold'],70)
            self.assertEqual(d['nested_d1_prior_role_receipt']['complete_child_count'],1494)
            self.assertEqual(d['nested_d1_role_receipt']['complete_child_count'],1500)
            self.assertLess(d['nested_d1_prior_role_receipt']['effective_end'],d['nested_d1_role_receipt']['effective_end'])
            self.assertEqual(d['prior_role_proof_id'],d['nested_d1_prior_role_receipt']['role_proof_id'])
            self.assertEqual(d['current_role_proof_id'],d['nested_d1_role_receipt']['role_proof_id'])
            self.assertEqual({p['path']for p in d['conditional_plan']['reference_entry_paths']},{'E2','E5','E6','E7'})
            self.assertEqual(len(d['conditional_plan']['conditional_pa_oco_observations']),3)
            self.assertTrue(all(d[k]is None for k in ('actual_capture_at','historical_actual_known_at','actual_entry',
                'actual_stop','target','reference_RR','formal_trade_eligible')))
            self.assertFalse(d['conditional_reference']['score_authority'])
            self.assertFalse(d['actual_order'])
        print('D1_NESTED_PA_FIXED',11,6,5,'legacy_lower=48','v12_lower=65.6','paths=44','gross=0')

    def test_original_fixed_nested_no_latest_shape(self):
        f,h,k=nested.inputs();c=Context(f,h,**k)
        self.assertEqual(c.score_pa(tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK'),[])

    def test_tampered_prior_receipt_rejected(self):
        c=self.ctx
        f=c.cache.frame;prior=c.at(len(f)-2)[0]
        rows=[r for r in c.opportunities()[1]if r['strategy']=='PA']
        pid=rows[0]['prior_role']['role_proof_id']
        receipt=next(r for p,r in prior if p.proof_id==pid)
        old=receipt['receipt_sha256']
        try:
            receipt['receipt_sha256']='0'*64
            with self.assertRaisesRegex(ValueError,'NESTED_D1_PA_PROOF_UNBOUND'):
                c.score_pa(tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        finally:
            receipt['receipt_sha256']=old

if __name__=='__main__':unittest.main()
