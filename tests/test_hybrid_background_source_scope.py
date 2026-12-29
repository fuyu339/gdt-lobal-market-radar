"""Synthetic causal source admission and existing v1.1/v1.2 score parity."""
from copy import deepcopy
import unittest
from src.research_simplified.hybrid_daily_candidate_context import evaluate_daily_candidates
from src.research_simplified.hybrid_math import digest
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified import hybrid_stage_score_v11 as v11, hybrid_stage_score_v12 as v12
from tests.test_hybrid_daily_candidate_context import TestD1CandidateContext

class TestBackgroundSourceScope(unittest.TestCase):
    def test_resealed_future_group_and_short_prefix_rejected(self):
        f=TestD1CandidateContext()
        daily,d,cap=f.inputs()
        _,e=f.evaluate(daily,d,cap)
        d['candidate_higher_context']=e[d['candidate_id']]
        good=v11.assess_detail(d)
        owner=v12.assess_detail(d)
        atom=good['components']['background_attention']['atoms']['background_W1']
        self.assertEqual(atom['lower'],2.5)
        self.assertEqual(owner['components']['background_attention']['atoms']['background_W1']['lower'],2.5)
        self.assertEqual(d['candidate_higher_context']['evidence']['W1']['latest_nominal_completed_group'],'2026-12-20')
        print('VERIFIED_EVENT_W1_DIRECTION',atom['lower'],owner['components']['background_attention']['atoms']['background_W1']['lower'])
        for transform in ('FUTURE_GROUP','SHORT_PREFIX','WRONG_START','BEYOND_SOURCE_UPPER'):
            bad=deepcopy(d)
            q=bad['candidate_higher_context'];w=q['evidence']['W1']
            if transform=='FUTURE_GROUP':
                w['latest_nominal_completed_group']=w['trailing_end']='2026-12-27'
            elif transform=='SHORT_PREFIX':w['trailing_contiguous_groups']=20
            elif transform=='WRONG_START':w['trailing_start']='2024-01-02'
            else:q['source_scope_upper']='2026-12-19'
            q['context_evidence_sha256']=digest({k:v for k,v in q.items()if k!='context_evidence_sha256'})
            with self.assertRaisesRegex(ValueError,'STAGE_V11_DIRECTION_PROOF'):
                v12.assess_detail(bad)
            print('REJECTED_RESEALED_CONTEXT',transform)
    def test_out_of_scope_source_row_and_invalid_label_rejected(self):
        f=TestD1CandidateContext()
        for transform in ('SHORT_DECLARATION','OUT_OF_SCOPE_INVALID','INVALID_OVERLAP','DUPLICATE_INVALID','CAPTURE_BEFORE_DECLARED_END'):
            daily,d,cap=f.inputs()
            if transform=='SHORT_DECLARATION':daily['scope_upper']='2026-12-19'
            elif transform=='OUT_OF_SCOPE_INVALID':daily['invalid_labels']=['2026-12-26']
            elif transform=='INVALID_OVERLAP':daily['invalid_labels']=['2026-12-24']
            elif transform=='DUPLICATE_INVALID':daily['invalid_labels']=['2026-12-25','2026-12-25']
            else:daily['scope_upper']='2026-12-26'
            with self.assertRaisesRegex(ValueError,'D1_CONTEXT_(DECLARED_DAILY_SCOPE|NATIVE_DAILY_LABEL_SCOPE)'):
                f.evaluate(daily,d,cap)
            print('REJECTED_SOURCE',transform)
    def test_valid_short_declared_source_does_not_invent_latest_d1(self):
        import pandas as pd
        f=TestD1CandidateContext()
        daily,d,cap=f.inputs();daily['scope_upper']='2026-12-24'
        h=daily['frame'].iloc[-250:].copy();h.index=pd.date_range(end='2026-12-26T08:00:00Z',periods=250,freq='4h')
        hcap='2026-12-26T12:02:00Z'
        d.update(strategy='G5',phase='EARLY_AB',display_threshold=60,execution_period='H4',
                 current_market_label=h.index[-1].isoformat(),B_nominal_observation=h.index[-1].isoformat(),
                 C_nominal_observation=None,actual_capture_at=None)
        _,e=evaluate_daily_candidates(daily,asset='SYNTHETIC_CONTEXT_ASSET',instrument='SYNTHETIC_CONTEXT',execution_frame=h,execution_frame_sha=_frame_digest(h)[1],
             execution_capture_at=hcap,analysis_at=hcap,details=[d],synthetic=True,execution_period='H4')
        q=e[d['candidate_id']];d['candidate_higher_context']=q;score=v12.assess_detail(d)
        atoms=score['components']['background_attention']['atoms']
        self.assertIsNone(q['evidence']['D1']['direction'])
        self.assertEqual(atoms['background_D1']['lower'],0)
        self.assertEqual(atoms['background_W1']['lower'],2)
        print('H4_D1_UNKNOWN_W1_ALIGNED',atoms['background_D1']['lower'],atoms['background_W1']['lower'])
