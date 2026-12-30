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

class TestPrivateDistinctRStructure(unittest.TestCase):
    def test_bound_private_lane_no_score_promotion_and_tamper(self):
        from copy import deepcopy
        from src.collectors.hybrid_twelve_current import PROVIDER
        from src.research_simplified.hybrid_stage_evidence import attach_private_distinct_r_structure as attach,private_distinct_r_structure_display as display
        f=TestKernel().fixture();h=k._frame_digest(f)[1];cap='2024-12-01T00:00:00+00:00'
        _,ds=k._calculate_bound(f,'TEST','TEST',PROVIDER,cap,h,synthetic=False,return_private_details=True)
        e=CurrentG12Evidence(f,'D1')
        src={'asset':'GTEST','period':'D1','frame':f,'frame_sha256':h,'captured_at':cap,'receipt_sha256s':['a'*64]}
        passed=[]
        for d in ds:
            d['roster_asset_id']='GTEST'
            old=deepcopy(d['stage_score_evidence'])
            if attach(d,source_record=src,evidence=e):passed.append(d)
            self.assertEqual(d['stage_score_evidence'],old)
            self.assertIsNone(d['formal_trade_eligible'])
        self.assertEqual(len(passed),4)
        for d in passed:
            self.assertFalse(display(d)['score_authority'])
            self.assertEqual(v.assess_detail(d)['components']['background_attention']['atoms']['attention_incremental']['state'],'UNKNOWN')
            bad=deepcopy(d);bad['conditional_distinct_r_structure']['R_structure']=25
            self.assertIsNone(display(bad))
            self.assertFalse(attach(d,source_record=dict(src,frame_sha256='b'*64),evidence=e))
            self.assertFalse(attach(d,source_record=dict(src,captured_at='2024-11-01T00:00:00+00:00'),evidence=e))

if __name__=='__main__':unittest.main()
