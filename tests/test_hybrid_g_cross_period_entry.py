import unittest
from copy import deepcopy
from tests import test_hybrid_g_entry_edge as old
from src.research_simplified.hybrid_higher_obstacles import _path_references,g_cross_period_entry_comparison
from src.research_simplified.hybrid_math import digest
from src.research_simplified.hybrid_phase_paired_report import _conditional_local_scenario_display

class GCrossPeriodEntry(unittest.TestCase):
    def example(self,strategy,offset=1.25,dynamic=False):
        d=old.GEntryEdge().example(strategy)
        sign=1 if d['direction']=='long' else -1
        # Fixed synthetic local fixture remains unchanged. Independent abstract
        # higher role inventory fixture isolates existing subset arithmetic.
        near=100.+sign*offset
        known=[dict(role='resistance'if sign==1 else'support',period='W1',method='horizontal',bounds=[near,near])]
        h=dict(candidate_id=d['candidate_id'],snapshot_id=d['snapshot_id'],source_daily_frame_sha256='a'*64,
               source_receipts_sha256='b'*64,evaluation_last_daily='2024-01-04')
        if dynamic:
            known=[]
            local=d['known_seven_path_reference']
            for x in local['paths']:x['nearest_known_raw_method']='trendline'
            local['reference_sha256']=digest({k:v for k,v in local.items()if k!='reference_sha256'})
        h['known_combined_layout_paths']=_path_references(d,known,h,'fixed')
        d['higher_obstacle_diagnostic']=h
        return d
    def test_mirrored_higher_entry_precedence(self):
        for strategy in ('G3','G4','G5','G6'):
            d=self.example(strategy);rows=g_cross_period_entry_comparison(d)
            self.assertEqual(len(rows),2)
            self.assertTrue(all(x['combined_precedence']=='CROSS_PERIOD_NEARER_EDGE_SUPERSEDES_LOCAL' and x['combined_known_subset_gross_RR']<x['entry_known_subset_gross_RR'] for x in rows))
            self.assertTrue(all(x['score_authority'] is False and x['global_first_obstacle'] is None and x['net_RR'] is None for x in rows))
            label,result=_conditional_local_scenario_display(d,d['conditional_plan'])
            self.assertIn('跨周期',label);self.assertEqual(rows,result)
            print('MIRROR_CROSS_PERIOD',strategy,[(x['path'],round(x['entry_known_subset_gross_RR'],6),round(x['combined_known_subset_gross_RR'],6))for x in rows])
    def test_overlap_unknown_resealed_tamper_dynamic(self):
        d=self.example('G5',1.)
        rows=g_cross_period_entry_comparison(d)
        self.assertEqual(rows[1]['combined_precedence'],'COMBINED_OVERLAP_OR_TIE_NO_SCENARIO');self.assertIsNone(rows[1]['combined_known_subset_gross_RR'])
        bad=deepcopy(d);r=bad['higher_obstacle_diagnostic']['known_combined_layout_paths'];r['paths'][0]['gross_scenario_RR']+=1
        r['reference_sha256']=digest({k:v for k,v in r.items()if k!='reference_sha256'})
        self.assertEqual(g_cross_period_entry_comparison(bad),[])
        self.assertIn('UNKNOWN',_conditional_local_scenario_display(bad,bad['conditional_plan'])[1])
        d=self.example('G6',dynamic=True)
        self.assertTrue(all(x['future_projection_must_be_rechecked'] for x in d['higher_obstacle_diagnostic']['known_combined_layout_paths']['paths']))
        self.assertTrue(all(x['dynamic_recheck_required'] for x in g_cross_period_entry_comparison(d)))
        self.assertEqual(g_cross_period_entry_comparison({**d,'lane':'PRIVATE_CURRENT_PRODUCT'}),[])
        print('CROSS_PERIOD_OVERLAP_RESEALED_DYNAMIC',2)
