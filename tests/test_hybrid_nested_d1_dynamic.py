"""Fixed prior D1 fixture, exact synthetic child encoding, no market replay."""
import unittest
import pandas as pd
from src.research_simplified.hybrid_nested_d1_dynamic import Context
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_g3456_kernel import Scope
from tests.test_hybrid_current_kernel import TestKernel

def inputs():
    f=TestKernel().fixture()
    # Deterministic engineering encoding only. No new daily OHLC wave;
    # exact extreme values occur once. No inference about real intraday path.
    rows=[]
    for v in f.itertuples():
        rows.append((v.open,v.high,v.low,v.close,True))
        rows.extend([(v.close,v.close,v.close,v.close,True)]*5)
    finer=pd.DataFrame(rows,index=pd.date_range(f.index[0],periods=len(rows),freq='4h',tz='UTC'),columns=f.columns)
    cap='2024-12-01T00:00:00+00:00'
    scope=Scope('SYNTHETIC_FIXED_D1_NESTED','SYNTHETIC_FIXTURE','D1',cap,_frame_digest(f)[1])
    return f,finer,dict(scope=scope,finer_sha=_frame_digest(finer)[1],captured_at=cap,synthetic=True)

class TestNested(unittest.TestCase):
    def test_fixed_exact_aggregation_role_and_candidates(self):
        f,h,k=inputs();c=Context(f,h,**k);s,rows=c.opportunities()
        self.assertGreater(s['role_count'],0);self.assertTrue(all(x['score_authority']is False and x['reference_RR']is None for x in rows))
        self.assertFalse(s['actual_provider_verified'])
        print('D1_H4_NESTED_FIXED',s)
        from src.research_simplified.hybrid_stage_score_v12 import assess_detail
        scored=c.score_approaches(tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        scores=[assess_detail(v)for v in scored]
        self.assertEqual(len(scores),20)
        self.assertAlmostEqual(min(v['score_lower']for v in scores),43.4336443041)
        self.assertAlmostEqual(max(v['score_lower']for v in scores),49.6225568218)
        self.assertTrue(all(not v['display_eligible']for v in scores))
        from copy import deepcopy
        from src.research_simplified.hybrid_math import digest
        for d in scored:
            atoms=d['stage_proof_ownership']['atoms']
            g,=atoms['position_geometry'];r,=atoms['position_original_role']
            scope=g['subject_material']['source'];key=g['observation_material']['evidence']['exact_origin_geometry']
            self.assertEqual(d['structure_id'],digest(scope+[key]))
            self.assertEqual(d['physical_id'],digest([d['structure_id'],d['strategy'],d['direction']]))
            self.assertEqual(d['candidate_id'],digest([d['snapshot_id'],d['strategy'],key,d['direction']]))
            evidence=r['observation_material']['evidence']
            self.assertEqual(evidence['role'],d['original_role'])
            self.assertEqual(evidence['current_proof'],d['nested_d1_role_receipt'])
            self.assertEqual(evidence['role'],evidence['current_proof']['raw_member_role'])
        # Mutated legacy pre-period identity must not clear the strict gate,
        # even when physical identity has been resealed to match it.
        bad=deepcopy(scored[-1]);bad['structure_id']=digest(scope[:2]+[key])
        bad['physical_id']=digest([bad['structure_id'],bad['strategy'],bad['direction']])
        self.assertEqual(assess_detail(bad)['score_lower'],0)

        self.assertTrue(all(v['conditional_plan']['provisional_watch_paths'][0]['future_projection_must_be_rechecked']for v in scored))
        self.assertTrue(all(v['reference_RR']is None and v['formal_trade_eligible']is None for v in scored))
        print('D1_NESTED_DYNAMIC_SCORES',len(scores),min(v['score_lower']for v in scores),max(v['score_lower']for v in scores))
    def test_finer_gap_aggregate_mismatch_and_actual_fail(self):
        f,h,k=inputs();z=h.iloc[:-1].copy()
        with self.assertRaisesRegex(ValueError,'FINER_COVERAGE'):Context(f,z,**(k|{'finer_sha':_frame_digest(z)[1]}))
        z=h.copy();z.iloc[0,1]+=.01
        with self.assertRaisesRegex(ValueError,'AGGREGATION'):Context(f,z,**(k|{'finer_sha':_frame_digest(z)[1]}))
        with self.assertRaises(PermissionError):Context(f,h,**(k|{'synthetic':False}))
    def test_prefix_proof_unchanged_by_later_valid_daily_mutation(self):
        f,h,k=inputs();c=Context(f,h,**k);old=c.at(248)
        f=f.copy();h=h.copy();f.iloc[-1,:4]*=2;h.iloc[-6:,:4]*=2
        c2=Context(f,h,**(k|{'scope':Scope(k['scope'].instrument_id,'SYNTHETIC_FIXTURE','D1',k['captured_at'],_frame_digest(f)[1]),
            'finer_sha':_frame_digest(h)[1]}));new=c2.at(248)
        self.assertEqual(old[1],new[1])
        self.assertEqual([(p.method,p.role,p.anchor_labels,p.reaction_ids,p.bounds,p.projection_model,r['derived_finer_sha256'])for p,r in old[0]],
                         [(p.method,p.role,p.anchor_labels,p.reaction_ids,p.bounds,p.projection_model,r['derived_finer_sha256'])for p,r in new[0]])
