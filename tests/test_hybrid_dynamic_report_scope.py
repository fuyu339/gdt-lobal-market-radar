"""Safe aggregate-only reporting controls, no market observations."""
import unittest
from copy import deepcopy
from src.research_simplified.hybrid_report_diagnostics import observation_inventory,describe_method_scope
from src.research_simplified.hybrid_scope_correction import correct_scope_labels

class TestDynamicReportScope(unittest.TestCase):
    def branches(self):
        return {'PA_G12':{'period':'H4','source_scope':'H4_HORIZONTAL_AND_CONDITIONAL_NONH_PA','approach_counts':{'NONHORIZONTAL_PA_NO_LATEST_STANDARD_SHAPE':1},'position_geometry_role_counts':{'horizontal|DETECTED':4}},
                'G3456':{'period':'H4','dynamic_role_scope':'H4_CONDITIONAL_TREND_CHANNEL','methods':{},'counts':{},
                         'strategy_counts':{'G5':{'A_LOCAL_ORIGINAL_DYNAMIC_ROLE_PROVED':3,'A_LOCAL_ORIGINAL_ROLE_PROVED':8,'PHASE_ROWS':1,'TERMINAL_NOT_CURRENT_CANDIDATE':1},'G6':{}}}}
    def test_candidate_path_not_current_inventory(self):
        inv=observation_inventory(self.branches())
        self.assertEqual(inv['position_inventory']['effective_candidate_role_scope'],'HORIZONTAL_AND_CONDITIONAL_TREND_CHANNEL_G3456')
        self.assertEqual(inv['position_inventory']['current_root_by_position']['trendline']['effective_candidate_roles'],None)
        self.assertEqual(inv['by_strategy']['G5']['original_observation_count'],1)
        self.assertEqual(inv['by_strategy']['G5']['dynamic_original_A_prefix_observations'],3)
        self.assertTrue(inv['by_strategy']['G5']['A_prefix_observations_not_unique_candidates'])
        self.assertIn('H4_HORIZONTAL_AND_CONDITIONAL_TREND_CHANNEL_G3456',describe_method_scope(inv,period='H4',method_scope='H4_HORIZONTAL_AND_CONDITIONAL_NONH_PA'))
    def test_old_saved_scope_metadata_correction_preserves_score_and_time(self):
        inv=observation_inventory(self.branches())
        # Mimic original writer's stale text, retaining only already-verified
        # strategy aggregate counts. No actual report or price source used.
        pos=inv['position_inventory'];pos.pop('g3456_dynamic_role_scope');pos['effective_candidate_role_scope']='HORIZONTAL_ONLY'
        d={'schema':'GDT_HYBRID_PRIVATE_REPORT_V1','lane':'PRIVATE_CURRENT_PRODUCT','publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED',
           'method_scope':'H4_HORIZONTAL_AND_CONDITIONAL_NONH_PA;HORIZONTAL_ONLY_CURRENT_MODEL','candidate_count':0,
           'report_generated_at_utc':'fixed-metadata-only','boards':{'global':[],'etf':[]},'coverage':[
               {'instrument_id':'G20','period':'H4','strategy_status':{'PA':'COMPUTED','G5':'COMPUTED'},'observation_inventory':inv,'method_scope':'H4_HORIZONTAL_AND_CONDITIONAL_NONH_PA'},
               {'instrument_id':'G20','period':'D1','strategy_status':{'PA':'NOT_RUN'},'method_scope':'HORIZONTAL_ONLY_CURRENT_MODEL'}],
           'score_diagnostics':[{'instrument_id':'G20','execution_period':'H4','strategy':'G5','strategy_status':'COMPUTED','candidate_detail_count':0,'unblocked_max':None,'original_observations':{}}]}
        original=deepcopy(d);q=correct_scope_labels(d)
        self.assertEqual(d,original)
        self.assertEqual(q['candidate_count'],0);self.assertEqual(q['boards'],d['boards'])
        self.assertEqual(q['report_generated_at_utc'],d['report_generated_at_utc'])
        self.assertEqual(q['score_diagnostics'][0]['candidate_detail_count'],0)
        self.assertEqual(q['method_scope'],'H4_HORIZONTAL_AND_CONDITIONAL_NONH_PA;H4_HORIZONTAL_AND_CONDITIONAL_TREND_CHANNEL_G3456')
        self.assertEqual(q['coverage'][1]['method_scope'],'NOT_RUN')
        self.assertEqual(correct_scope_labels(q),q)
if __name__=='__main__':unittest.main()
