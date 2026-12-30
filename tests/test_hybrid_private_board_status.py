import unittest
from src.research_simplified.hybrid_phase_paired_report import private_board_status,_render_lines

class PrivateBoardStatus(unittest.TestCase):
    def test_private_partial_global_and_unrun_etf_separate_from_formal_A(self):
        d={'lane':'PRIVATE_CURRENT_PRODUCT','generated_at_utc':'2026-12-30T00:00:00+00:00',
            'boards':{'new':{'global':[{'symbol':'SYNTH','strategy':'G6','direction':'short','score_lower':60.6,'direction_conflict':False}],'etf':[]},
                      'old':{'global':[],'etf':[]}},
            'pool_coverage':{'global':{'coverage':'PARTIAL','ranking_status':'PARTIAL_SCOPE_ONLY'},
                             'etf':{'coverage':'NOT_RUN','ranking_status':'NOT_RUN'}},
            'pair_rows':[],'coverage':[],'safe_summary':{},'stage_score_definition':None}
        states=private_board_status(d)
        self.assertEqual(states['global']['A_formal'],{'status':'NOT_RUN_EVIDENCE_INCOMPLETE','displayed_assets':None})
        self.assertEqual(states['global']['B_basic_candidate']['displayed_assets'],1)
        self.assertEqual(states['etf']['B_basic_candidate']['status'],'NOT_RUN')
        # The prefix before per-candidate details is enough to validate the
        # reporting change without rerendering any sealed historical report.
        lines=[]
        for line in _render_lines(d):
            if '同候选实际评分' in line:break
            lines.append(line)
        self.assertEqual(sum('A榜（正式机会）：NOT_RUN' in line for line in lines),2)
        self.assertTrue(any('ETF A/B榜验收状态' in line and 'NOT_RUN' in line for line in lines))
        self.assertTrue(any('四套独立阶段评分，不是四列历史版本' in line for line in lines))
        self.assertIsNone(private_board_status(dict(d,lane='SYNTHETIC_ONLY')))
