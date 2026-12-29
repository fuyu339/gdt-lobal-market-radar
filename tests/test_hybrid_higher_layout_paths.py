import unittest
from collections import Counter
import pandas as pd
from tests import test_hybrid_higher_obstacles as higher
from tests import test_hybrid_current_kernel as prior
from src.research_simplified.hybrid_higher_obstacles import evaluate,_path_references
from src.research_simplified.hybrid_current_kernel import _calculate_bound,_frame_digest
from src.research_simplified.hybrid_g3456_kernel import PrefixCache,Scope
from src.research_simplified.hybrid_nonhorizontal_roles import inventory_handoff
from src.research_simplified.hybrid_seven_obstacle_inventory import compile_inventory
from src.research_simplified.hybrid_known_seven_path_reference import calculate
class HigherLayoutPaths(unittest.TestCase):
    def run_fixed(self,period):
        daily,kw=higher.HigherObstacleTest().fixture()
        if period=='H4':
            f=prior.TestKernel().fixture();f.index=kw['execution_frame'].index;f.iloc[-1]=[100.,100.3,97.,100.1,True]
            iid=kw['instrument'];cap=kw['execution_capture_at']
        else:
            f=daily['frame'].iloc[-250:].copy();iid='SYNTHETIC_G12_REF';cap=daily['captured_at']
        h=_frame_digest(f)[1];cache=PrefixCache(f,Scope(iid,kw['source'],period,cap,h))
        a,rows=_calculate_bound(f,iid,iid,kw['source'],cap,h,synthetic=True,period=period,return_private_details=True,prefix_cache=cache,tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        _,roles=inventory_handoff(cache,synthetic=True,return_private_details=True)
        inv=compile_inventory(cache,roles,synthetic=True)
        for r in rows:r['known_seven_path_reference']=calculate(r,inv)
        kw.update(execution_frame=f,execution_frame_sha=h,details=rows,instrument=iid,execution_period=period,execution_capture_at=cap)
        from unittest.mock import patch
        from src.research_simplified.hybrid_math import old
        from src.research_simplified import hybrid_higher_hypothetical_corridor as corr
        original=corr.refine_fib_detector_cutoff
        def validate_fib(frame,period,root,oracle,audits,narrow,*,members):
            result=original(frame,period,root,oracle,audits,narrow,members=members)
            self.assertIsNone(original(frame,period,root,oracle,audits,
                {**narrow,'dynamic_scope':'UNPROVED'},members=members))
            self.assertIsNone(original(frame,period,root,oracle,audits,
                {**narrow,'higher_frame_sha256':'wrong'},members=members))
            # Tampered membership anywhere is not sufficient to prove a true
            # role. If this one is not nearby, the cutoff result may remain.
            extra=tuple(z for z in audits if z.role_status=='TESTING')
            self.assertIsNone(original(frame,period,root,oracle,audits,narrow,members=members+extra))
            return result
        with patch.object(old,'_automatic_candidates',wraps=old._automatic_candidates) as detector, patch.object(corr,'refine_fib_detector_cutoff',side_effect=validate_fib):
            summary,res=evaluate(daily,**kw)
        if period=='D1':
            # One nominal W1 detector pass and one derived-end-clock synthetic audit pass.
            self.assertEqual(sum(call.args[1]=='W1' for call in detector.call_args_list),2)

        refs=[r['known_combined_layout_paths']for r in res.values()if r['known_combined_layout_paths']]
        paths=[v for r in refs for v in r['paths']]
        if period=='H4':
            from copy import deepcopy
            from tests.test_hybrid_phase_paired_report import scope,E,NOW
            from src.research_simplified import hybrid_phase_paired_report as report,hybrid_stage_score_v12 as v12
            from src.research_simplified.hybrid_math import digest
            local_pairs=[q for row in rows for q in row['known_seven_path_reference']['exclusive_pa_ranges']]
            combined_pairs=[q for r in refs for q in r['exclusive_pa_ranges']]
            self.assertEqual((len(local_pairs),len(combined_pairs)),(72,72))
            self.assertTrue(all(q['known_subset_gross_RR_range'] is None and q['score_authority'] is False
                and q['global_first_obstacle'] is None and q['net_RR'] is None and q['actual_order'] is False
                for q in local_pairs+combined_pairs))
            for row in rows:row['higher_obstacle_diagnostic']=res[row['candidate_id']]
            aa={'instrument_id':iid,'symbol':iid,'pool':'global','name':'固定合成'}
            ss=[scope(aa,rows,'H4')]
            d=report._build(ss,synthetic=True,fixture_roster=[aa,E],now=NOW,model_definition_sha=v12.DEFINITION_SHA256)
            html=report._render(d).decode()
            self.assertEqual(html.count('PA E8局部互斥条件毛RR范围'),24)
            self.assertEqual(html.count('PA E8跨周期互斥条件毛RR范围'),24)
            self.assertEqual(d['boards']['new']['global'],[])
            self.assertEqual(d['pool_coverage']['etf']['coverage'],'NOT_RUN')
            # Even a resealed diagnostic cannot alter the exact pair arithmetic.
            bad=deepcopy(d)
            raw=bad['pair_rows'][0]['detail']['higher_obstacle_diagnostic']['known_combined_layout_paths']
            raw['exclusive_pa_ranges'][0]['known_subset_gross_RR_range']=[100,100]
            raw['reference_sha256']=digest({k:v for k,v in raw.items() if k!='reference_sha256'})
            self.assertEqual(report._render(bad).decode().count('PA E8跨周期互斥条件毛RR范围'),23)
            bad=deepcopy(d)
            raw=bad['pair_rows'][0]['detail']['higher_obstacle_diagnostic']['known_combined_layout_paths']
            raw['execution_frame_sha256']='tampered'
            raw['reference_sha256']=digest({k:v for k,v in raw.items() if k!='reference_sha256'})
            self.assertEqual(report._render(bad).decode().count('PA E8跨周期互斥条件毛RR范围'),23)
            self.assertNotIn('exclusive_pa_ranges',str(d['safe_summary']))
            print('PUBLIC_E8_LOCAL_AND_COMBINED',len(local_pairs),len(combined_pairs),'both_range=0', 'SYNTHETIC_ONLY')

        self.assertTrue(all(r['global_first_obstacle']is None and r['net_RR']is None and r['score_authority']is False for r in refs))
        self.assertIsNone(summary['periods']['MN']['per_method'])
        print('CROSS_PERIOD_KNOWN_PATHS',period,len(rows),len(paths),Counter(v['status']for v in paths),[(v['path'],v['nearest_known_periods'],v['gross_scenario_RR'])for v in paths if v['gross_scenario_RR']is not None])
        local=rows[0]['known_seven_path_reference'];bad={**rows[0],'known_seven_path_reference':{**local,'source_frame_sha256':'wrong'}}
        with self.assertRaisesRegex(ValueError,'HIGHER_PATH_LOCAL_BINDING'):_path_references(bad,[],res[rows[0]['candidate_id']],h)
        if period=='D1':
            envelopes=[v for r in res.values()for v in r['known_higher_d02_path_envelopes']]
            self.assertEqual(len(envelopes),1);q=envelopes[0];e=q['receipt']
            self.assertEqual(q['path'],'ZONE_UPPER');self.assertEqual(e['period'],'W1')
            self.assertEqual((e['actual_raw_count'],e['all_oracle_hypothesis_count'],e['absent_fib_unknown_hypotheses']),(132,134,2))
            self.assertFalse(e['actual_geometry_complete']);self.assertEqual(e['formal_exclusions_added'],0)
            self.assertEqual((e['unresolved_possible_components'],e['unresolved_possible_raw_members'],e['absent_fib_in_relevant_components']),(1,134,2))
            self.assertEqual(e['possible_component_distance_lower_bound'],0.)
            self.assertAlmostEqual(e['selected_known_edge_distance'],4.206709304396867)
            self.assertIsNone(e['global_first_obstacle']);self.assertIsNone(e['effective_target']);self.assertIsNone(e['net_RR']);self.assertFalse(e['score_authority'])
            print('W1_D02_HYPOTHESIS',e)
            narrowed=q['conditional_horizontal_role_narrowing'];nr=narrowed['conditional_receipt']
            self.assertEqual((narrowed['horizontal_cutoff_excluded'],narrowed['horizontal_role_proved']),(40,48))
            self.assertEqual((narrowed['original_graph_role_slots'],narrowed['conditional_graph_role_slots']),(268,140))
            self.assertEqual((nr['unresolved_possible_components'],nr['unresolved_possible_raw_members'],nr['absent_fib_in_relevant_components']),(1,66,2))
            self.assertEqual(nr['possible_component_distance_lower_bound'],0.);self.assertEqual(narrowed['formal_exclusions_added'],0)
            self.assertEqual(narrowed['original_receipt_sha256'],e['receipt_sha256'])
            self.assertIsNone(nr['global_first_obstacle']);self.assertFalse(nr['score_authority'])
            print('CONDITIONAL_W1_ROLE_NARROWING',narrowed)
            dn=q['conditional_synthetic_weekly_dynamic_narrowing'];dr=dn['conditional_receipt']
            self.assertEqual(dn['dynamic_nested_role_counts'],{'trendline':15,'channel':14})
            self.assertEqual((dn['prior_role_slots'],dn['new_role_slots']),(140,111))
            self.assertEqual((dr['unresolved_possible_raw_members'],dr['absent_fib_in_relevant_components']),(52,2))
            self.assertEqual(dr['possible_component_distance_lower_bound'],0.)
            self.assertEqual(dn['formal_exclusions_added'],0);self.assertIsNone(dr['global_first_obstacle']);self.assertIsNone(dr['net_RR'])
            self.assertEqual(dn['prior_receipt_sha256'],nr['receipt_sha256'])
            # Nominal cutoff geometry remains hypothetical, not current projected price.
            self.assertIsNone(q['conditional_dynamic_reference'])
            from src.research_simplified.hybrid_phase_paired_report import _higher_dynamic_reference_details
            from copy import deepcopy
            rr=next(x['known_combined_layout_paths'] for x in res.values() if any(y is q for y in x['known_higher_d02_path_envelopes']))
            self.assertEqual(_higher_dynamic_reference_details(rr,[q]),[])
            bad=deepcopy(q);bad['conditional_dynamic_reference']={'net_RR':1.5,'conditional_gross_RR_ceiling':100}
            self.assertEqual(_higher_dynamic_reference_details(rr,[bad]),[])
            from tests.test_hybrid_phase_paired_report import scope,E,NOW
            from src.research_simplified import hybrid_phase_paired_report as report,hybrid_stage_score_v12 as v12
            for row in rows:row['higher_obstacle_diagnostic']=res[row['candidate_id']]
            aa={'instrument_id':iid,'symbol':iid,'pool':'global','name':'固定合成'}
            d=report._build([scope(aa,rows,'D1')],synthetic=True,fixture_roster=[aa,E],now=NOW,model_definition_sha=v12.DEFINITION_SHA256)
            label='W1斜向角色参考毛RR上限'
            self.assertNotIn(label,report._render(d).decode())
            self.assertEqual(d['boards']['new']['global'],[])
            self.assertEqual(d['pool_coverage']['etf']['coverage'],'NOT_RUN')
            tampered=deepcopy(d)
            detail=next(r['detail'] for r in tampered['pair_rows'] if r['detail']['higher_obstacle_diagnostic']['known_higher_d02_path_envelopes'])
            detail['higher_obstacle_diagnostic']['known_higher_d02_path_envelopes'][0]['conditional_dynamic_reference']={'conditional_gross_RR_ceiling':100,'net_RR':1.5}
            self.assertNotIn(label,report._render(tampered).decode())
            self.assertNotIn('conditional_dynamic_reference',str(d['safe_summary']))


            print('SEPARATE_SYNTHETIC_NESTED_W1_DYNAMIC',dn)
            fn=q['conditional_synthetic_fib_detector_cutoff'];fr=fn['conditional_receipt']
            self.assertEqual(fn['cutoff_fib_context_count'],2)
            self.assertEqual(fn['nearby_parent_status_counts'],{'TESTING':15})
            self.assertEqual((fn['cutoff_fib_prior_role_slots'],fn['cutoff_fib_new_role_slots']),(111,107))
            self.assertEqual(fr['absent_fib_unknown_hypotheses'],2)
            self.assertEqual(fr['absent_fib_in_relevant_components'],0)
            self.assertEqual(fn['frozen_terminal_context_eligibility'],'UNKNOWN_UNCHANGED')
            self.assertEqual(fn['formal_exclusions_added'],0)
            self.assertIsNone(fr['global_first_obstacle']);self.assertFalse(fr['score_authority'])
            print('SEPARATE_FIB_CUTOFF_COUNTERFACTUAL',fn)



        return a,rows,summary,paths
    def test_fixed_H4_no_skipped_nearer(self):
        a,rows,s,paths=self.run_fixed('H4')
        self.assertEqual((len(rows),len(paths),s['higher_snapshots']),(24,96,2));self.assertEqual(a['strategy_results']['PA']['at_least70'],0)
        self.assertTrue(all(v['gross_scenario_RR'] is None for v in paths))
    def test_fixed_D1_W1_path_actual_reference(self):
        a,rows,s,paths=self.run_fixed('D1')
        self.assertEqual((len(rows),len(paths),s['higher_snapshots']),(11,22,1))
        gross=[p for p in paths if p['gross_scenario_RR'] is not None];self.assertEqual(len(gross),1)
        self.assertEqual((gross[0]['path'],gross[0]['nearest_known_periods']),('ZONE_UPPER',['W1']))
        self.assertAlmostEqual(gross[0]['gross_scenario_RR'],5.72302112204102)
