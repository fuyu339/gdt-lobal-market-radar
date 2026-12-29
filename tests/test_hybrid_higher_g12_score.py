"""New higher A/B same-capture scoring, not a market backtest."""
import unittest
from copy import deepcopy
from src.research_simplified.hybrid_higher_g12 import evaluate,score_details
from src.research_simplified.hybrid_stage_score_v12 import assess_detail
from src.research_simplified.hybrid_math import digest
from tests.test_hybrid_higher_g12 import HigherG12

class ScoreHigher(unittest.TestCase):
    def test_actual_fixed_raw_a_b_receipts_score_once(self):
        d,k=HigherG12().inputs();s,rows=evaluate(d,**k)
        kw=dict(execution_frame=k['execution_frame'],execution_frame_sha=k['execution_frame_sha'],
            instrument=k['instrument'],source=k['source'],captured_at=k['execution_capture_at'],synthetic=True)
        details=score_details(rows,**kw);scores=[assess_detail(r)for r in details]
        self.assertEqual(len(scores),46)
        self.assertAlmostEqual(min(x['score_lower']for x in scores),44.8404600428)
        self.assertAlmostEqual(max(x['score_lower']for x in scores),52.3532790573)
        self.assertEqual(sum(x['display_eligible']for x in scores),0)
        self.assertTrue(all(x['origin_period']=='W1'and x['reference_RR']is None and x['formal_trade_eligible']is None for x in details))
        self.assertTrue(all('background_W1' in x['missing_facts'] for x in scores))
        self.assertTrue(all(x['positive_atom_proof_ledger']['position_original_role']['status']=='PROVED_DISTINCT'for x in scores))
        invalid=deepcopy(rows[:1]);invalid[0]['market_label']='2026-12-27'
        invalid[0]['receipt_sha256']=digest({k:v for k,v in invalid[0].items()if k!='receipt_sha256'})
        with self.assertRaisesRegex(ValueError,'SCORE_BINDING'):score_details(invalid,**kw)
        print('NEW_W1_AB_SYNTHETIC',len(scores),min(x['score_lower']for x in scores),max(x['score_lower']for x in scores))

    def test_public_rejects_non_synthetic_scope_and_unbound_high_origin(self):
        from src.research_simplified.hybrid_conditional_plan import build
        d,k=HigherG12().inputs()
        with self.assertRaisesRegex(ValueError,'PUBLIC_HIGHER_G12_SYNTHETIC_ONLY'):
            evaluate(d,**(k|{'synthetic':False}))
        with self.assertRaisesRegex(ValueError,'PUBLIC_HIGHER_G12_SYNTHETIC_ONLY'):
            evaluate(d,**(k|{'source':'UNADMITTED'}))
        kw=dict(execution_frame=k['execution_frame'],execution_frame_sha=k['execution_frame_sha'],
            instrument=k['instrument'],source=k['source'],captured_at=k['execution_capture_at'],synthetic=True)
        _,rows=evaluate(d,**k)
        with self.assertRaisesRegex(ValueError,'PUBLIC_HIGHER_G12_SYNTHETIC_ONLY'):
            score_details(rows,**(kw|{'synthetic':False}))
        detail=score_details(rows[:1],**kw)[0]
        self.assertTrue(detail['conditional_plan']['provisional_watch_paths'])
        for field in ('higher_g12_role_receipt','stage_proof_ownership'):
            tampered=deepcopy(detail);tampered.pop(field)
            self.assertFalse(build(tampered).get('provisional_watch_paths'))
        detail['lane']='PRIVATE_CURRENT_PRODUCT'
        self.assertFalse(build(detail).get('provisional_watch_paths'))
