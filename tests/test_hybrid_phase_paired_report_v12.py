"""Actual 1.2 ownership scorer into report; no actual source access."""
import json
from unittest import TestCase
from src.research_simplified import hybrid_phase_paired_report as p
from src.research_simplified import hybrid_stage_score_v12 as v12
from tests.test_hybrid_phase_paired_report import A,E,scope,NOW
from tests.test_hybrid_daily_candidate_context import TestD1CandidateContext

class TestV12Report(TestCase):
    def test_exact_review_ownership_scope(self):
        f=TestD1CandidateContext();_,d,_=f.inputs()
        result=p._build([scope(A,[d])],synthetic=True,fixture_roster=[A,E],now=NOW,
                        model_definition_sha=v12.DEFINITION_SHA256)
        self.assertEqual(result['schema'],'GDT_STAGE_PAIRED_PRIVATE_REPORT_V1_2')
        self.assertEqual(set(result['boards']),{'old','v1_0','v1_1','new'})
        row=result['pair_rows'][0]
        self.assertEqual(row['new']['score_lower'],0)
        self.assertEqual(row['v1_1']['score_lower'],row['new']['v1_1_score_lower'])
        self.assertEqual(row['v1_0']['score_lower'],row['new']['v1_0_score_lower'])
        self.assertEqual(row['new']['ownership_status'],'OWNERSHIP_NOT_RETAINED')
        summary=result['safe_summary']['by_strategy']['G3']
        self.assertEqual(summary['ownership_receipt_status_counts'],{'OWNERSHIP_NOT_RETAINED':1})
        self.assertGreater(summary['ownership_reason_counts']['OWNERSHIP_MISSING_POSITIVE_PROOF'],0)
        self.assertNotIn(d['candidate_id'],json.dumps(result['safe_summary']))
        self.assertIn('证据归属',p._render(result).decode())
