from unittest import TestCase
from tests import test_hybrid_higher_obstacles as fixture_module
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_higher_g12 import evaluate
from src.research_simplified.hybrid_math import digest

class HigherG12(TestCase):
    def inputs(self):
        d,k=fixture_module.HigherObstacleTest().fixture()
        f=d['frame'].iloc[-250:]
        args={v:k[v]for v in ('asset','instrument','source','execution_capture_at','analysis_at','synthetic')}
        args.update(execution_frame=f,execution_frame_sha=_frame_digest(f)[1],tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        return d,args

    def test_fixed_raw_fixture_proves_weekly_approach_geometry(self):
        d,k=self.inputs();summary,rows=evaluate(d,**k)
        self.assertEqual(summary['periods']['W1']['known_roles'],48)
        self.assertEqual(summary['periods']['MN']['known_roles'],0)
        self.assertEqual(summary['conditional_candidate_count'],46)
        self.assertEqual(sum(r['strategy']=='G1'for r in rows),26)
        self.assertEqual(sum(r['strategy']=='G2'for r in rows),20)
        self.assertEqual(len({r['candidate_id']for r in rows}),len(rows))
        for r in rows:
            self.assertEqual(r['receipt_sha256'],digest({k:v for k,v in r.items()if k!='receipt_sha256'}))
            self.assertEqual(r['origin_period'],'W1');self.assertEqual(r['observation_period'],'D1')
            self.assertTrue(r['evidence_B']['approach']);self.assertFalse(r['score_authority'])
            self.assertIsNotNone(r['reference_layout']['provisional_buffered_boundary'])
            self.assertIsNone(r['stage_score']);self.assertIsNone(r['reference_RR'])
            self.assertIsNone(r['actual_fill']);self.assertIsNone(r['formal'])

    def test_post_week_adverse_daily_close_excludes_role(self):
        d,k=self.inputs()
        _,before=evaluate(d,**k)
        # Modify only the final, incomplete higher-period daily observation.
        # Completed W1 snapshot cannot change, but invalid current A must disappear.
        f=d['frame'].copy();f.iloc[-1,:4]=[90.,90.5,89.5,90.]
        d.update(frame=f,frame_sha256=_frame_digest(f)[1])
        l=f.iloc[-250:];k.update(execution_frame=l,execution_frame_sha=_frame_digest(l)[1])
        s,after=evaluate(d,**k)
        self.assertGreater(s['counts']['ELAPSED_D1_ADVERSE_CLOSE_ROLE_NOT_CURRENT'],0)
        self.assertFalse(any(r['strategy']=='G1'for r in after))
        self.assertTrue(any(r['strategy']=='G1'for r in before))

    def test_tamper_capture_and_source_bounds(self):
        d,k=self.inputs();k["execution_frame_sha"]='bad'
        with self.assertRaisesRegex(ValueError,'FRAME_CAPTURE'):evaluate(d,**k)
        d,k=self.inputs();d['scope_upper']='2026-12-29'
        with self.assertRaisesRegex(ValueError,'TIME'):evaluate(d,**k)
