"""Same-source weekly diagonal A and current approach score proof."""
from unittest import TestCase
from copy import deepcopy
from tests.test_hybrid_higher_g12 import HigherG12
from src.research_simplified.hybrid_higher_dynamic_g12 import evaluate
from src.research_simplified.hybrid_higher_g12 import score_details
from src.research_simplified.hybrid_stage_score_v12 import assess_detail
from src.research_simplified.hybrid_math import digest

class DynamicScore(TestCase):
    def test_fixed_nested_approach_score_and_reprojection_risk(self):
        d,k=HigherG12().inputs();_,rows=evaluate(d,**k)
        v=dict(execution_frame=k['execution_frame'],execution_frame_sha=k['execution_frame_sha'],
            instrument=k['instrument'],source=k['source'],captured_at=k['execution_capture_at'],synthetic=True)
        details=score_details(rows,**v);scores=[assess_detail(x)for x in details]
        self.assertEqual(len(scores),29)
        self.assertAlmostEqual(min(x['score_lower']for x in scores),45.3763523209)
        self.assertAlmostEqual(max(x['score_lower']for x in scores),48.8006434748)
        self.assertTrue(all(not x['display_eligible']for x in scores))
        self.assertTrue(all(x['conditional_plan']['provisional_watch_paths'][0]['future_projection_must_be_rechecked'] for x in details))
        self.assertTrue(all(x['reference_RR']is None and x['formal_trade_eligible']is None for x in details))
        bad=deepcopy(rows[:1]);bad[0]['evidence_A']['model']['slope']+=.1
        bad[0]['receipt_sha256']=digest({a:b for a,b in bad[0].items()if a!='receipt_sha256'})
        with self.assertRaisesRegex(ValueError,'DYNAMIC_PROJECTION_BINDING'):score_details(bad,**v)
        print('W1_DYNAMIC_SCORES',len(scores),min(x['score_lower']for x in scores),max(x['score_lower']for x in scores))
