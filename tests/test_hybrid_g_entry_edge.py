import unittest
from copy import deepcopy
from tests.test_hybrid_conditional_plan import fixture
from src.research_simplified.hybrid_math import digest
from src.research_simplified.hybrid_conditional_plan import build,known_local_obstacle
from src.research_simplified.hybrid_known_seven_path_reference import calculate,compact_reference_inventory,verify_owner_reference,g_stage_entry_edge_comparison

class GEntryEdge(unittest.TestCase):
    def example(self,strategy,overlap=False,close_edge=True):
        early=strategy in ('G5','G6');long=strategy in ('G3','G5');sign=1 if long else -1
        d=fixture(strategy);b='2024-01-02T00:00:00+00:00';c=None if early else '2024-01-03T00:00:00+00:00';now='2024-01-04T00:00:00+00:00'
        stop=100.-sign*1.2;close=100.+sign*2.
        d.update(lane='SYNTHETIC_ONLY',direction='long'if long else'short',instrument_id='SYNTHETIC_G_LAYOUT',execution_period='D1',current_market_label=now,
            reference_current_close=close,position_type='horizontal',conditional_model_protection=stop,B_nominal_observation=b,C_nominal_observation=c,D_nominal_observation=None)
        o=d['stage_proof_ownership'];atoms=o['atoms']
        def replace(name,kind,e):
            sm={'source':['SYNTHETIC','SYNTHETIC_ONLY','D1'],'identity':name};om={'source_frame_sha256':'fixed','evidence':e}
            atoms[name]=[{'kind':kind,'subject':digest(sm),'observation':digest(om),'subject_material':sm,'observation_material':om}]
        replace('breakout_valid','G_BREAKOUT_B',{'breakout_bar':[[b]],'breakout_boundary':[99.,101.],'prior_ATR':2.,'original_buffer':.2})
        if c:replace('c_first_independent_retest','G_FIRST_RETEST_C',{'first_retest_bar':[[c]]})
        replace('protection_valid','CONDITIONAL_G_BREAKOUT_PROTECTION',{'frozen_model_stop':stop,'post_breakout_status':'OBSERVE'if early else'ACTIVE',
            'evaluation_clock':now,'current_close':close,'layout_basis':{'current_bounds':[99.,101.],'breakout_bounds':[99.,101.],
            'tick_size':.01,'atr_prior':2.,'target_buffer':.1,'stop_buffer':.2,'projection_kind':'STATIC_ORIGINAL_ZONE','B_label':b,'C_label':c,'D_label':None}})
        o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
        far=100.+sign*4.;near=100.+sign*(1. if overlap else 1.5)
        role='resistance' if long else 'support'
        d['nearest_known_local_obstacle']=known_local_obstacle(rows=[dict(identity='far',geometry=True,anchor=True,role_verified=True,
            role=role,method='horizontal',stars=3,lower=far,upper=far)] if close_edge else [],direction=d['direction'],entry=close,atr=2.)
        d['conditional_plan']=build(d)
        raw=[];known=[]
        for ident,edge in ([('far',far),('near',near)] if close_edge else [('near',near)]):
            raw.append(dict(identity=ident,method='horizontal',bounds=[edge,edge],geometry=True,role_state='EXACT_CURRENT_VALID_RAW_ROLE',proved_role=role))
            known.append(dict(identity=ident,method='horizontal',bounds=[edge,edge],role=role,proof_id=('a' if ident=='far'else'b')*64,role_scope='CURRENT_CONDITIONAL_VALID_RAW_HORIZONTAL',formal=None))
        inv={'schema':'GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','score_authority':False,
            'actual_global_first_obstacle_verified':False,'snapshot_id':d['snapshot_id'],'instrument_id':d['instrument_id'],'period':d['execution_period'],
            'current_market_label':now,'raw_geometry_in_memory':raw,'known_geometry':known,'source_frame_sha256':'fixed'}
        d['known_seven_path_reference']=calculate(d,inv)
        self.assertTrue(verify_owner_reference(d,compact_reference_inventory(inv),'fixed'))
        return d
    def test_mirrored_nearer_entry_role(self):
        for strategy in ('G3','G4','G5','G6'):
            d=self.example(strategy);rows=g_stage_entry_edge_comparison(d)
            self.assertEqual(len(rows),2)
            self.assertTrue(all(x['status']=='CLOSER_ENTRY_ROLE_SUPERSEDES_CLOSE_EDGE' and x['entry_known_subset_gross_RR']<x['observed_close_conditioned_gross_RR'] for x in rows))
            self.assertTrue(all(x['effective_target'] is None and x['net_RR'] is None and x['score_authority'] is False for x in rows))
            from src.research_simplified.hybrid_phase_paired_report import _conditional_local_scenario_display
            label,value=_conditional_local_scenario_display(d,d['conditional_plan'])
            self.assertIn('逐路径障碍优先对照',label);self.assertEqual(value,rows)
            print(strategy,[(x['path'],round(x['observed_close_conditioned_gross_RR'],6),round(x['entry_known_subset_gross_RR'],6))for x in rows])
    def test_overlap_and_resealed_arithmetic(self):
        d=self.example('G5',True);rows=g_stage_entry_edge_comparison(d)
        self.assertEqual(rows[1]['status'],'ENTRY_OVERLAP_OR_TIE_NO_SCENARIO');self.assertIsNone(rows[1]['entry_known_subset_gross_RR'])
        bad=deepcopy(d);r=bad['known_seven_path_reference'];r['paths'][0]['gross_scenario_RR']+=1
        r['reference_sha256']=digest({k:v for k,v in r.items()if k!='reference_sha256'})
        self.assertEqual(g_stage_entry_edge_comparison(bad),[])
        self.assertEqual(g_stage_entry_edge_comparison({**d,'lane':'PRIVATE_CURRENT_PRODUCT'}),[])
        from src.research_simplified.hybrid_phase_paired_report import _conditional_local_scenario_display
        self.assertIn('UNKNOWN',_conditional_local_scenario_display(bad,bad['conditional_plan'])[1])

    def test_closer_observed_edge_missing_from_entry_inventory(self):
        # A valid observed-close raw barrier is independently retained.
        # If the entry inventory drops that nearer barrier, a farther
        # subset edge cannot be promoted to a plausible RR.
        for strategy in ('G3','G4','G5','G6'):
            d=self.example(strategy);plan=d['conditional_plan']
            sign=1 if d['direction']=='long'else -1
            close=d['reference_current_close'];far=close+sign*2.5
            role='resistance' if sign==1 else 'support'
            raw=dict(identity='farther',method='horizontal',bounds=[far,far],geometry=True,role_state='EXACT_CURRENT_VALID_RAW_ROLE',proved_role=role)
            known=dict(identity='farther',method='horizontal',bounds=[far,far],role=role,proof_id='d'*64,role_scope='CURRENT_CONDITIONAL_VALID_RAW_HORIZONTAL',formal=None)
            inv={'schema':'GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
                'score_authority':False,'actual_global_first_obstacle_verified':False,'snapshot_id':d['snapshot_id'],
                'instrument_id':d['instrument_id'],'period':d['execution_period'],'current_market_label':d['current_market_label'],
                'raw_geometry_in_memory':[raw],'known_geometry':[known],'source_frame_sha256':'fixed'}
            r=calculate(d,inv);d['known_seven_path_reference']=r
            self.assertTrue(all(x['status']=='CLOSE_BOUND_NEARER_EDGE_MISSING_NO_SCENARIO' and x['gross_scenario_RR'] is None for x in r['paths']))
            self.assertTrue(verify_owner_reference(d,compact_reference_inventory(inv),'fixed'))
            rows=g_stage_entry_edge_comparison(d)
            self.assertEqual(len(rows),2)
            self.assertTrue(all(x['entry_known_subset_gross_RR'] is None for x in rows))
            # Re-sealing a fabricated farther positive RR is not evidence.
            from src.production.costs import gross_rr
            bad=deepcopy(d);ref=bad['known_seven_path_reference']
            for x in ref['paths']:
                target=far-sign*.1
                x.update(status='CONDITIONAL_KNOWN_ROLE_SUBSET_IF_RETAINED',nearest_known_raw_method='horizontal',
                         nearest_known_raw_edge=far,nearest_role_proof_id='d'*64,known_subset_buffered_target=target,
                         gross_scenario_RR=gross_rr(x['reference_entry'],x['reference_stop'],target,d['direction']))
            ref['reference_sha256']=digest({k:v for k,v in ref.items()if k!='reference_sha256'})
            self.assertEqual(g_stage_entry_edge_comparison(bad),[])
            from src.research_simplified.hybrid_phase_paired_report import _conditional_local_scenario_display
            self.assertIn("UNKNOWN",_conditional_local_scenario_display(bad,bad["conditional_plan"])[1])
            from src.research_simplified.hybrid_higher_obstacles import _path_references,g_cross_period_entry_comparison
            h=dict(candidate_id=d['candidate_id'],snapshot_id=d['snapshot_id'],source_daily_frame_sha256='a'*64,
                source_receipts_sha256='b'*64,evaluation_last_daily='2024-01-04')
            h['known_combined_layout_paths']=_path_references(d,[dict(role=role,period='W1',method='horizontal',bounds=[far,far])],h,'fixed')
            d['higher_obstacle_diagnostic']=h
            combined=g_cross_period_entry_comparison(d)
            self.assertEqual(len(combined),2)
            self.assertTrue(all(x['combined_known_subset_gross_RR'] is None for x in combined))
            # Additional independent higher-period evidence can resolve
            # the precedence, but only if strictly closer than the omitted
            # observed-close barrier (not by substituting a farther target).
            closer=close+sign*.5
            h['known_combined_layout_paths']=_path_references(d,[dict(role=role,period='W1',method='horizontal',bounds=[closer,closer])],h,'fixed')
            combined=g_cross_period_entry_comparison(d)
            self.assertEqual(len(combined),2)
            self.assertTrue(all(x['combined_known_subset_edge']==closer and x['combined_known_subset_gross_RR']>0 for x in combined))

    def test_entry_only_role_reaches_paired_report_without_close_edge(self):
        from tests.test_hybrid_phase_paired_report import A,E,NOW,scope,c
        from src.research_simplified import hybrid_phase_paired_report as report
        for strategy in ('G3','G4','G5','G6'):
            d=self.example(strategy,close_edge=False)
            self.assertFalse(d['conditional_plan'].get('conditional_local_target_scenarios'))
            ratios=g_stage_entry_edge_comparison(d)
            self.assertEqual(len(ratios),2)
            self.assertTrue(all(r['status']=='NO_CLOSE_EDGE_SCENARIO' and r['entry_known_subset_gross_RR']>0 and r['observed_close_conditioned_gross_RR'] is None and r['net_RR'] is None for r in ratios))
            model=report._build([scope(A,[c('same',strategy,59,98,direction=d['direction'])])],synthetic=True,fixture_roster=[A,E],now=NOW)
            model['pair_rows'][0]['detail'].update(d)
            before=deepcopy(model['safe_summary'])
            html=report._render(model).decode()
            self.assertTrue('G布局逐路径障碍优先对照' in html,strategy)
            self.assertTrue('NO_CLOSE_EDGE_SCENARIO' in html,strategy)
            self.assertEqual(before,model['safe_summary'])
