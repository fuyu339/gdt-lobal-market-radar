"""New explicitly selected v1.1 report path, fixed synthetic owner-context fixture."""
import json
from copy import deepcopy
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from src.research_simplified import hybrid_phase_paired_report as p
from src.research_simplified import hybrid_stage_score as v10,hybrid_stage_score_v11 as v11
from tests.test_hybrid_phase_paired_report import A,E,scope,NOW
from tests.test_hybrid_daily_candidate_context import TestD1CandidateContext

class TestV11Report(TestCase):
    def test_explicit_review_context_same_event_three_models(self):
        fixture=TestD1CandidateContext();daily,d,cap=fixture.inputs()
        _,events=fixture.evaluate(daily,d,cap)
        d['candidate_higher_context']=events[d['candidate_id']]
        original=deepcopy(d)
        result=p._build([scope(A,[d])],synthetic=True,fixture_roster=[A,E],now=NOW,
                        model_definition_sha=v11.DEFINITION_SHA256)
        self.assertEqual(d,original)
        self.assertEqual(result['schema'],'GDT_STAGE_PAIRED_PRIVATE_REPORT_V1_1')
        self.assertEqual(set(result['boards']),{'old','v1_0','new'})
        row=result['pair_rows'][0]
        self.assertEqual(row['new']['candidate_id'],d['candidate_id'])
        self.assertEqual(row['v1_0']['score_lower'],row['new']['v1_0_score_lower'])
        self.assertEqual(row['old']['score_lower'],d['score_lower'])
        self.assertEqual(row['new']['context_status'],'CURRENT_CONDITIONAL_SAME_EVENT_BACKGROUND')
        self.assertEqual(result['safe_summary']['stage_score_version'],v11.VERSION)
        self.assertEqual(result['safe_summary']['by_strategy']['G3']['v1_1_context_status_counts'],
                         {'CURRENT_CONDITIONAL_SAME_EVENT_BACKGROUND':1})
        self.assertIn('1.0（仅对照）',p._render(result).decode())
        safe=json.dumps(result['safe_summary'])
        self.assertNotIn(d['candidate_id'],safe)
        self.assertNotIn(d['candidate_higher_context']['context_evidence_sha256'],safe)
        with TemporaryDirectory() as t:
            output=Path(t).resolve()/'new-capture'
            got=p._write(result,output)
            self.assertEqual(got['file_receipt']['status'],'COMPLETE_PRIVATE_REPORT_WRITE')
            self.assertEqual((output/'paired-report.json').stat().st_mode&0o777,0o600)
            with self.assertRaisesRegex(ValueError,'OUTPUT_EXISTS'):p._write(result,output)

    def test_unbound_and_unknown_model_never_default_to_v11(self):
        fixture=TestD1CandidateContext();_,d,_=fixture.inputs()
        scopes=[scope(A,[d])]
        default=p._build(scopes,synthetic=True,fixture_roster=[A,E],now=NOW)
        self.assertEqual(default['safe_summary']['stage_score_version'],v10.VERSION)
        self.assertNotIn('v1_0',default['boards'])
        chosen=p._build(scopes,synthetic=True,fixture_roster=[A,E],now=NOW,
                        model_definition_sha=v11.DEFINITION_SHA256)
        row=chosen['pair_rows'][0]
        self.assertEqual(row['new']['context_status'],'UNKNOWN_OR_UNBOUND')
        self.assertEqual(row['new']['score_lower'],row['v1_0']['score_lower'])
        self.assertEqual(row['new']['components']['background_attention']['atoms']['background_W1']['lower'],0)
        with self.assertRaisesRegex(ValueError,'MODEL_DEFINITION_NOT_REGISTERED'):
            p._build(scopes,synthetic=True,fixture_roster=[A,E],model_definition_sha='0'*64)
        # No candidate still exposes exact reviewed version, not UNKNOWN/1.0.
        empty=p._build([scope(A,[])],synthetic=True,fixture_roster=[A,E],model_definition_sha=v11.DEFINITION_SHA256)
        self.assertEqual(empty['safe_summary']['stage_score_version'],v11.VERSION)
        self.assertEqual(empty['safe_summary']['total_paired_count'],0)
