from copy import deepcopy
from unittest import TestCase
from src.research_simplified import hybrid_background_report as report, hybrid_phase_paired_report as paired
from src.research_simplified import hybrid_stage_score_v12 as v12
from tests.test_hybrid_phase_paired_report import A,E,scope,NOW
from tests import test_hybrid_daily_candidate_context as fixtures

class TestBackgroundReport(TestCase):
    def test_real_producer_to_paired_html_and_wrong_binding_fail_closed(self):
        fixture=fixtures.TestD1CandidateContext();daily,d,cap=fixture.inputs()
        _,events=fixture.evaluate(daily,d,cap)
        d['candidate_higher_context']=events[d['candidate_id']]
        result=paired._build([scope(A,[d])],synthetic=True,fixture_roster=[A,E],now=NOW,model_definition_sha=v12.DEFINITION_SHA256)
        row=result['pair_rows'][0]
        context=report.describe(row['detail'],row['new'],row)
        self.assertEqual(set(context),{'W1','MN'})
        self.assertGreater(context['W1']['已计可靠分'],0)
        self.assertEqual(context['W1']['已计可靠分'],row['new']['components']['background_attention']['atoms']['background_W1']['lower'])
        self.assertIn('已完成高周期方向与实际独立背景得分',paired._render(result).decode())
        self.assertNotIn('candidate_higher_context',str(context))
        bad=deepcopy(row)
        bad['detail']['candidate_higher_context']['snapshot_id']='wrong'
        self.assertEqual(report.describe(bad['detail'],bad['new'],bad),{})
        bad=deepcopy(row)
        bad['new']['positive_atom_proof_ledger'].pop('background_W1')
        self.assertEqual(report.describe(bad['detail'],bad['new'],bad),{})
