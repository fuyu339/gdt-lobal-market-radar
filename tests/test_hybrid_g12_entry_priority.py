"""Fixed original G1/G2 watch-zone arithmetic and nearer known role comparisons."""
import unittest
from copy import deepcopy
from tests.test_hybrid_conditional_plan import fixture
from src.research_simplified.hybrid_g12_prospective import prospective_layout
from src.research_simplified.hybrid_conditional_plan import build,known_local_obstacle
from src.research_simplified.hybrid_math import digest,proximity
from src.research_simplified.hybrid_known_seven_path_reference import calculate,compact_reference_inventory,verify_owner_reference,g_stage_entry_edge_comparison
from src.research_simplified.hybrid_higher_obstacles import _path_references,g_cross_period_entry_comparison
from src.research_simplified.hybrid_phase_paired_report import _early_g12_scenario_display

class G12EntryPriority(unittest.TestCase):
    def example(self,strategy,overlap=False,dynamic_near=False,close_edge=True):
        # Retain fixed original G12ReferenceTarget geometry; only independently
        # mocked synthetic opposing role inventory adds a nearer entry edge.
        d=fixture('G1');sign=1 if strategy=='G1' else -1
        direction='long'if sign==1 else'short';close=100.+2*sign
        now='2024-01-02T00:00:00+00:00'
        d.update(lane='SYNTHETIC_ONLY',strategy=strategy,direction=direction,instrument_id='SYNTHETIC_G12_REF',origin_period='D1',execution_period='D1',current_market_label=now,reference_current_close=close)
        p=prospective_layout(instrument=d['instrument_id'],period='D1',direction=direction,lower=99.,upper=101.,current_close=close,atr_prior=2.,tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        role='resistance'if sign==1 else'support';far=100.+4*sign;near=100.+(1 if overlap else 1.5)*sign
        known_close=known_local_obstacle(rows=[dict(identity='far',geometry=True,anchor=True,role_verified=True,role=role,method='horizontal',stars=3,lower=far,upper=far)] if close_edge else [],direction=direction,entry=close,atr=2.)
        d['conditional_reference']={'scope':'PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY','reference_current_close':close,'score_authority':False,'prospective_layout':p,'nearest_known_local_obstacle':known_close}
        o=d['stage_proof_ownership'];atom=o['atoms']['g12_approach'][0]
        d['original_role']='support' if sign==1 else 'resistance'
        pr=proximity(lower=99.,upper=101.,role=d['original_role'],price=close,low=close,high=close,atr=2.)
        atom['observation_material']['evidence']={'current_bar':[[now,*[close.hex()]*4]],'current_bar_closed':[True],'projected_bounds':[99.,101.],'proximity_ATR':2.,'approach_gate':pr,'prospective_reference':p,'known_local_obstacle':known_close}
        distance=deepcopy(atom);distance['kind']='G12_PROXIMITY_QUALITY';distance['observation_material']['evidence']={'bar_touches':pr['current_bar_touches'],'distance_pct':pr['distance_pct'],'distance_atr':pr['distance_atr']}
        distance['observation']=digest(distance['observation_material']);o['atoms']['g12_proximity_quality']=[distance]
        atom['observation']=digest(atom['observation_material']);o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
        d['conditional_plan']=build(d);self.assertEqual(len(d['conditional_plan'].get('early_reference_target_scenarios',[])),2 if close_edge else 0)
        raw=[];known=[]
        for ident,edge in ([('far',far),('near',near)] if close_edge else [('near',near)]):
            method='trendline' if ident=='near' and dynamic_near else 'horizontal'
            raw.append(dict(identity=ident,method=method,bounds=[edge,edge],geometry=True,role_state='EXACT_CURRENT_VALID_RAW_ROLE',proved_role=role))
            known.append(dict(identity=ident,method=method,bounds=[edge,edge],role=role,proof_id=('a'if ident=='far'else'b')*64,role_scope='CURRENT_CONDITIONAL_DYNAMIC_PROJECTION' if method=='trendline' else 'CURRENT_CONDITIONAL_VALID_RAW_HORIZONTAL',formal=None))
        inv={'schema':'GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','score_authority':False,
             'actual_global_first_obstacle_verified':False,'snapshot_id':d['snapshot_id'],'instrument_id':d['instrument_id'],'period':'D1','current_market_label':now,'raw_geometry_in_memory':raw,'known_geometry':known,'source_frame_sha256':'fixed'}
        d['known_seven_path_reference']=calculate(d,inv)
        self.assertTrue(verify_owner_reference(d,compact_reference_inventory(inv),'fixed'))
        return d
    def test_mirror_g12_reference_nearer_and_higher(self):
        for strategy in ('G1','G2'):
            d=self.example(strategy);rows=g_stage_entry_edge_comparison(d)
            self.assertEqual(len(rows),2)
            self.assertTrue(all(x['status']=='CLOSER_ENTRY_ROLE_SUPERSEDES_CLOSE_EDGE' and x['observed_close_conditioned_gross_RR']>x['entry_known_subset_gross_RR'] and x['stop_basis']=='PROVISIONAL_EARLY_G12' for x in rows))
            label,shown=_early_g12_scenario_display(d,d['conditional_plan'])
            self.assertIn('提前临时保护',label);self.assertEqual(shown,rows)
            sign=1 if strategy=='G1' else -1;edge=100.+1.25*sign
            h=dict(candidate_id=d['candidate_id'],snapshot_id=d['snapshot_id'],source_daily_frame_sha256='a'*64,source_receipts_sha256='b'*64,evaluation_last_daily='2024-01-02')
            h['known_combined_layout_paths']=_path_references(d,[dict(role='resistance'if sign==1 else'support',period='W1',method='horizontal',bounds=[edge,edge])],h,'fixed')
            d['higher_obstacle_diagnostic']=h
            result=g_cross_period_entry_comparison(d)
            self.assertEqual(len(result),2)
            self.assertTrue(all(x['combined_precedence']=='CROSS_PERIOD_NEARER_EDGE_SUPERSEDES_LOCAL' and x['combined_known_subset_gross_RR']<x['entry_known_subset_gross_RR'] and x['formal_trade_eligible'] is None and x['net_RR'] is None and x['score_authority'] is False for x in result))
            self.assertEqual(result,_early_g12_scenario_display(d,d['conditional_plan'])[1])
            print('G12_PROVISIONAL_MIRROR',strategy,[(x['path'],round(x['observed_close_conditioned_gross_RR'],6),round(x['entry_known_subset_gross_RR'],6),round(x['combined_known_subset_gross_RR'],6))for x in result])
    def test_resealed_adverse_or_invalid_current_bar_cannot_supply_provisional_paths(self):
        for strategy in ('G1','G2'):
            for adverse in (True,False):
                d=self.example(strategy);sign=1 if strategy=='G1' else -1
                close=100.-2*sign if adverse else d['reference_current_close']
                p=d['conditional_reference']['prospective_layout']
                p['reference_buffer_basis']['current_close']=close
                d['reference_current_close']=close
                d['conditional_reference']['reference_current_close']=close
                a=d['stage_proof_ownership']['atoms']['g12_approach'][0]
                ev=a['observation_material']['evidence'];ev['prospective_reference']=p
                # For adverse close rebind obstacle distance as well, so the
                # independently proved edge cannot accidentally mask the bug.
                known=d['conditional_reference']['nearest_known_local_obstacle']
                known['distance']=sign*(known['nearest_known_edge']-close)
                ev['known_local_obstacle']=known
                o,h,l,c=(close,close,close,close) if adverse else (close,close-.1,close,close)
                ev['current_bar']=[[d['current_market_label'],*[float(x).hex() for x in (o,h,l,c)]]]
                a['observation']=digest(a['observation_material'])
                owner=d['stage_proof_ownership'];owner['ownership_sha256']=digest({k:v for k,v in owner.items()if k!='ownership_sha256'})
                result=build(d)
                self.assertFalse(result.get('provisional_watch_paths'),(strategy,adverse))
                self.assertFalse(result.get('early_reference_target_scenarios'),(strategy,adverse))

    def test_overlap_and_resealed_tamper_no_old_scenario(self):
        d=self.example('G1',True);rows=g_stage_entry_edge_comparison(d)
        self.assertEqual(rows[1]['status'],'ENTRY_OVERLAP_OR_TIE_NO_SCENARIO')
        self.assertIsNone(rows[1]['entry_known_subset_gross_RR'])
        bad=deepcopy(d);r=bad['known_seven_path_reference'];r['paths'][0]['gross_scenario_RR']+=1
        r['reference_sha256']=digest({k:v for k,v in r.items()if k!='reference_sha256'})
        self.assertEqual(g_stage_entry_edge_comparison(bad),[])
        self.assertEqual(g_stage_entry_edge_comparison({**d,'lane':'PRIVATE_CURRENT_PRODUCT'}),[])
        self.assertIn('UNKNOWN',_early_g12_scenario_display(bad,bad['conditional_plan'])[1])

    def test_mirrored_dynamic_obstacle_combined_replay_and_paired_report(self):
        for strategy in ('G1','G2'):
            d=self.example(strategy,dynamic_near=True)
            sign=1 if strategy=='G1' else -1
            local=g_stage_entry_edge_comparison(d)
            self.assertEqual(len(local),2)
            self.assertTrue(all(x['dynamic_recheck_required'] for x in local))
            h=dict(candidate_id=d['candidate_id'],snapshot_id=d['snapshot_id'],
                source_daily_frame_sha256='a'*64,source_receipts_sha256='b'*64,evaluation_last_daily='2024-01-02')
            # Higher horizontal role is farther; exact local dynamic obstacle
            # still wins both paths. Its time-sensitive status must survive.
            edge=100.+3*sign
            h['known_combined_layout_paths']=_path_references(d,[dict(role='resistance' if sign==1 else 'support',
                period='W1',method='horizontal',bounds=[edge,edge])],h,'fixed')
            d['higher_obstacle_diagnostic']=h
            combined=g_cross_period_entry_comparison(d)
            self.assertEqual(len(combined),2)
            self.assertTrue(all(x['dynamic_recheck_required'] and x['combined_precedence']=='COMBINED_RETAINS_LOCAL_EDGE'
                and x['combined_known_subset_gross_RR']==x['entry_known_subset_gross_RR']
                and x['net_RR'] is None and x['score_authority'] is False for x in combined))
            self.assertEqual(_early_g12_scenario_display(d,d['conditional_plan'])[1],combined)
            # Rehashing without mandatory dynamic recheck cannot pass report replay.
            bad=deepcopy(d);r=bad['higher_obstacle_diagnostic']['known_combined_layout_paths']
            r['paths'][0].pop('future_projection_must_be_rechecked')
            r['reference_sha256']=digest({k:v for k,v in r.items()if k!='reference_sha256'})
            self.assertEqual(g_cross_period_entry_comparison(bad),[])
            self.assertIn('UNKNOWN',_early_g12_scenario_display(bad,bad['conditional_plan'])[1])
            print('G12_DYNAMIC_COMBINED_MIRROR',strategy,[(x['path'],x['combined_known_subset_gross_RR'])for x in combined], 'recheck_required')

    def test_entry_only_role_reaches_paired_report_without_close_edge(self):
        from tests.test_hybrid_phase_paired_report import A,E,NOW,scope,c
        from src.research_simplified import hybrid_phase_paired_report as report
        for strategy in ('G1','G2'):
            d=self.example(strategy,close_edge=False)
            ratios=g_stage_entry_edge_comparison(d)
            self.assertEqual(len(ratios),2)
            self.assertTrue(all(r['status']=='NO_CLOSE_EDGE_SCENARIO' and r['entry_known_subset_gross_RR']>0 and r['observed_close_conditioned_gross_RR'] is None and r['net_RR'] is None for r in ratios))
            model=report._build([scope(A,[c('same',strategy,59,98,direction=d['direction'])])],synthetic=True,fixture_roster=[A,E],now=NOW)
            model['pair_rows'][0]['detail'].update(d)
            before=deepcopy(model['safe_summary'])
            html=report._render(model).decode()
            self.assertTrue('G1/G2提前临时保护（非实际止损、未触发）' in html, strategy)
            self.assertTrue('NO_CLOSE_EDGE_SCENARIO' in html, strategy)
            self.assertEqual(before,model['safe_summary'])
            self.assertFalse(d['conditional_plan']['score_authority'])
