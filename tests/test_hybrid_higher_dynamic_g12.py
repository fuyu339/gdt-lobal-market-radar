from unittest import TestCase
from tests.test_hybrid_higher_g12 import HigherG12
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_higher_dynamic_g12 import evaluate,_project_time
from src.research_simplified.hybrid_math import digest
import pandas as pd


class HigherDynamicG12(TestCase):
    def test_fixed_real_program_29_nested_roles_and_daily_projections(self):
        d,k=HigherG12().inputs();s,rows=evaluate(d,**k)
        self.assertEqual(s['counts'],{'trendline|PROVED_COMPLETED_W1_ROLE':15,'G1|OBSERVED_PROXIMITY':14,'G2|OBSERVED_PROXIMITY':15,'channel|PROVED_COMPLETED_W1_ROLE':14})
        self.assertEqual(len(rows),29)
        for r in rows:
            a=r['evidence_A'];m=a['model']
            self.assertEqual(r['receipt_sha256'],digest({k:v for k,v in r.items()if k!='receipt_sha256'}))
            self.assertEqual(len(a['elapsed_close_checks']),3)
            self.assertEqual(a['projection_at'],'2025-02-13T00:00:00+00:00')
            self.assertEqual(a['bounds'],[a['elapsed_close_checks'][-1]['projection']]*2)
            q=_project_time(m,complete_idx=57,completed_end=a['completed_end'],at=a['completed_end'])
            self.assertAlmostEqual(a['bounds'][0]-q,3/7*m['slope'])
            self.assertIsNotNone(r['reference_layout']['provisional_buffered_boundary'])
            self.assertFalse(r['score_authority']);self.assertIsNone(r['reference_RR']);self.assertIsNone(r['formal'])
        print('W1_DYNAMIC_AB_FIXED_SYNTH',s['conditional_candidate_count'],s['counts'])

    def test_adverse_partial_week_does_not_rewrite_original_recognition(self):
        d,k=HigherG12().inputs();_,before=evaluate(d,**k)
        f=d['frame'].copy();f.iloc[-1,:4]=[90.,90.5,89.5,90.]
        d.update(frame=f,frame_sha256=_frame_digest(f)[1])
        x=f.iloc[-250:];k.update(execution_frame=x,execution_frame_sha=_frame_digest(x)[1])
        s,after=evaluate(d,**k)
        self.assertGreater(sum(v for k,v in s['counts'].items()if k.endswith('ELAPSED_D1_ADVERSE_CLOSE')),0)
        self.assertFalse(any(r['strategy']=='G1'for r in after))
        self.assertTrue(any(r['strategy']=='G1'for r in before))
        previous={r['structure_id']:r['evidence_A']['nested_proof'] for r in before}
        for r in after:
            if r['structure_id'] in previous:self.assertEqual(previous[r['structure_id']],r['evidence_A']['nested_proof'])

    def test_real_lane_and_tamper_block(self):
        d,k=HigherG12().inputs()
        blocked,rows=evaluate(d,**{**k,'synthetic':False})
        self.assertFalse(rows);self.assertIn('NOT_RUN',blocked['status'])
        with self.assertRaisesRegex(ValueError,'PARITY'):evaluate(d,**{**k,'execution_frame_sha':'wrong'})
        with self.assertRaisesRegex(ValueError,'ELAPSED_TIME'):_project_time({'recognition_idx':0},complete_idx=57,completed_end=pd.Timestamp('2025-02-13T00:00:00Z'),at=pd.Timestamp('2025-02-12T00:00:00Z'))
