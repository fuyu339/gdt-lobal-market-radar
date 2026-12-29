"""Fixed D1/H4 synthetic proof -> current local edge/risk scenarios."""
import unittest
from tests.test_hybrid_nested_d1_dynamic import inputs
from src.research_simplified.hybrid_nested_d1_dynamic import Context
from src.research_simplified.hybrid_nonhorizontal_roles import inventory_handoff
from src.research_simplified.hybrid_seven_obstacle_inventory import compile_inventory
from src.research_simplified.hybrid_known_seven_path_reference import calculate

class TestNestedReference(unittest.TestCase):
    def test_no_serialized_role_transport_and_local_scenarios(self):
        f,h,k=inputs();c=Context(f,h,**k)
        _,hand=inventory_handoff(c.cache,synthetic=True,return_private_details=True)
        old=compile_inventory(c.cache,hand,synthetic=True)
        new=compile_inventory(c.cache,hand,synthetic=True,nested_d1_context=c)
        self.assertEqual(sum(v['method'] in ('trendline','channel') for v in old['known_geometry']),0)
        self.assertEqual(sum(v['method'] in ('trendline','channel') for v in new['known_geometry']),23)
        self.assertIsNone(new['effective_target']);self.assertFalse(new['score_authority'])
        with self.assertRaises(PermissionError):
            compile_inventory(c.cache,hand,synthetic=False,nested_d1_context=c)
        with self.assertRaises(PermissionError):
            compile_inventory(Context(f,h,**k).cache,hand,synthetic=True,nested_d1_context=c)
        scored=c.score_approaches(tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        a=[p for d in scored for p in calculate(d,old)['paths']]
        b=[p for d in scored for p in calculate(d,new)['paths']]
        self.assertEqual(len(a),len(b));self.assertEqual(len(b),20)
        self.assertTrue(all(d['reference_RR'] is None for d in scored))
        for x,y in zip(a,b):
            if x['gross_scenario_RR'] is not None and y['gross_scenario_RR'] is not None:
                self.assertLessEqual(y['gross_scenario_RR'],x['gross_scenario_RR'])
        print('NESTED_D1_CURRENT_LOCAL_PATHS',len(b),sum(p['gross_scenario_RR'] is not None for p in a),
              sum(p['gross_scenario_RR'] is not None for p in b),
              sum(p['nearest_known_raw_method'] in ('trendline','channel') for p in b))

    def test_nested_same_owner_scan_to_report(self):
        from pathlib import Path
        import tempfile
        from unittest.mock import patch
        import json
        from src.research_simplified import hybrid_owner_scan as scan, hybrid_phase_paired_report as report
        from src.research_simplified.hybrid_stage_score_v12 import DEFINITION_SHA256
        f,h,k=inputs();cap=k['captured_at']
        finer=dict(frame=h,frame_sha256=k['finer_sha'],captured_at=cap,asset='G18',period='H4',invalid_labels=[])
        # Mock only admitted source boundary, exact prior synthetic input.
        with patch.object(scan,'_read',side_effect=[(f,cap,.01,1,None),finer])as read:
            r=scan.run_synthetic_owner(Path('/unused'), 'G18','D1',return_private_details=True,include_nested_d1_synthetic=True)
        self.assertEqual(read.call_count,2)
        self.assertEqual(r['nested_d1_context']['separately_scored_g12_count'],20)
        self.assertEqual(r['nested_d1_context']['g12_counts'],{'G1':11,'G2':9})
        self.assertEqual(r['nested_d1_context']['pa_score_status'],'NO_MATCHING_NESTED_PA_A_B')
        self.assertEqual(r['role_inventory']['role_counts_by_method']['trendline'],12)
        self.assertEqual(r['role_inventory']['role_counts_by_method']['channel'],11)
        self.assertEqual(r['branch_errors'],{})
        details=r['candidate_details']['candidates']
        nested=[d for d in details if 'nested_d1_role_receipt' in d]
        self.assertEqual(len(nested),20)
        self.assertTrue(all(d['reference_RR'] is None and 'known_seven_path_reference' in d for d in nested))
        self.assertTrue(all(len(d['entry_local_corridors'])==len(d['known_seven_path_reference']['paths']) for d in nested))
        self.assertTrue(all(c['global_first_obstacle'] is None and c['net_RR'] is None and c['score_authority'] is False
                            for d in nested for c in d['entry_local_corridors']))
        q=r['entry_local_corridor_summary']
        self.assertEqual(q['paths'],sum(len(d.get('entry_local_corridors',[])) for d in details))
        self.assertEqual(sum(q['by_status'].values()),q['paths']);self.assertTrue(q['no_price_values'])
        print('NESTED_OWNER_ENTRY_CORRIDORS',sum(len(d['entry_local_corridors']) for d in nested),q)

        self.assertFalse(r['actual_market'])
        with tempfile.TemporaryDirectory()as temp:
            path=Path(temp)/'out'
            report.write_same_process([r],path,synthetic=True,model_definition_sha=DEFINITION_SHA256)
            data=json.loads((path/'paired-report.json').read_text())
            self.assertEqual(data['lane'],'SYNTHETIC_ONLY');self.assertEqual(data['M5'],'LOCKED')
            print('NESTED_D1_OWNER_REPORT',len(details),len(nested),len(data['boards']['new']['global']),
                data['pool_coverage']['etf']['coverage'])

    def test_existing_pa_waveform_complete_owner_report(self):
        from pathlib import Path
        import tempfile,json
        from unittest.mock import patch
        from tests.test_hybrid_nested_d1_pa import fixed_pa_inputs
        from src.research_simplified import hybrid_owner_scan as scan, hybrid_phase_paired_report as report
        from src.research_simplified.hybrid_stage_score_v12 import DEFINITION_SHA256
        f,h,k=fixed_pa_inputs();cap=k['captured_at']
        finer=dict(frame=h,frame_sha256=k['finer_sha'],captured_at=cap,asset='G18',period='H4',invalid_labels=[])
        with patch.object(scan,'_read',side_effect=[(f,cap,.01,1,None),finer]):
            r=scan.run_synthetic_owner(Path('/unused'),'G18','D1',return_private_details=True,include_nested_d1_synthetic=True)
        self.assertEqual(r['nested_d1_context']['separately_scored_pa_count'],11)
        self.assertEqual(r['branch_errors'],{})
        details=r['candidate_details']['candidates']
        pa=[d for d in details if d['strategy']=='PA' and 'nested_d1_prior_role_receipt' in d]
        self.assertEqual(len(pa),11)
        self.assertEqual(sum(len(d['known_seven_path_reference']['paths'])for d in pa),44)
        self.assertTrue(all(d['target'] is None and d['reference_RR'] is None for d in pa))
        with tempfile.TemporaryDirectory()as temp:
            path=Path(temp)/'out'
            report.write_same_process([r],path,synthetic=True,model_definition_sha=DEFINITION_SHA256)
            data=json.loads((path/'paired-report.json').read_text());ids={d['candidate_id']for d in pa}
            matched=[d for d in data['pair_rows']if d['candidate_id'] in ids]
            self.assertEqual(len(matched),11)
            self.assertTrue(all(d['new']['score_lower']==65.6 and not d['new']['display_eligible'] for d in matched))
            print('NESTED_D1_PA_OWNER_REPORT',len(details),len(pa),len(data['boards']['new']['global']),data['pool_coverage']['etf']['coverage'])
