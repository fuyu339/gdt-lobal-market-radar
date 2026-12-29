import unittest
from tests.test_hybrid_current_kernel import TestKernel
from src.research_simplified import hybrid_current_kernel as k,hybrid_stage_score_v12 as v
from src.research_simplified.hybrid_stage_evidence import attach_synthetic_distinct_r_structure_diagnostic as proof
from src.research_simplified.hybrid_local_evidence import CurrentG12Evidence

class TestDistinctRStructure(unittest.TestCase):
    def test_existing_fixed_actual_ohlc_source_route(self):
        f=TestKernel().fixture();h=k._frame_digest(f)[1]
        _,ds=k._calculate_bound(f,'SYNTHETIC_R','SYNTHETIC_R','SYNTHETIC_FIXTURE','2024-12-01T00:00:00+00:00',h,synthetic=True,return_private_details=True)
        self.assertEqual(len(ds),10)
        passed=[d for d in ds if 'conditional_distinct_r_structure'in d]
        self.assertEqual(len(passed),4)
        for d in ds:
            a=v.assess_detail(d)['components']['background_attention']['atoms']['attention_incremental']
            self.assertEqual(a['state'],'UNKNOWN');self.assertEqual(a['lower'],0)
            self.assertNotIn('attention_incremental',d['stage_proof_ownership']['atoms'])
        for d in passed:
            x=d['conditional_distinct_r_structure']
            self.assertEqual((x['R_structure'],x['original_S_contribution'],x['pivot_count']),(100,12,6))
            self.assertFalse(x['score_authority'])
            self.assertEqual(x['incremental_mapping'],'UNKNOWN_NO_FROZEN_MAPPING')
        # Same producer cannot be applied to actual private data or wrong frame.
        e=CurrentG12Evidence(f,'D1')
        for d in passed:
            original=dict(d,lane='PRIVATE_CURRENT_PRODUCT')
            self.assertFalse(proof(original,evidence=e,identity=(),source='SYNTHETIC_FIXTURE',frame_sha=h,signal_indices=(249,)))
            self.assertFalse(proof(d,evidence=e,identity=(),source='SYNTHETIC_FIXTURE',frame_sha='wrong',signal_indices=(249,)))
if __name__=='__main__':unittest.main()
