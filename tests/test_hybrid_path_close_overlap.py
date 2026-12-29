"""Observed overlap cannot disappear at a distinct prospective entry."""
import unittest
from tests import test_hybrid_pa_e4_entry_priority as prior
from tests import test_hybrid_g_entry_edge as gprior
from src.research_simplified.hybrid_conditional_plan import build, known_local_obstacle
from src.research_simplified.hybrid_known_seven_path_reference import calculate, compact_reference_inventory, verify_owner_reference, g_stage_entry_edge_comparison
from src.research_simplified.hybrid_higher_obstacles import _path_references, g_cross_period_entry_comparison

class PathOverlap(unittest.TestCase):
    def test_retained_overlap_mirrored_pa_g_layouts(self):
        fixtures=[prior.PaE4EntryPriority().example(side) for side in ('long','short')]
        fixtures.extend(gprior.GEntryEdge().example(s) for s in ('G3','G4','G5','G6'))
        for d in fixtures:
            side=d['direction'];sign=1 if side=='long' else -1
            role='resistance' if sign==1 else 'support'
            close=d['reference_current_close']
            far=close+sign*3.
            raw=dict(identity='later',method='horizontal',bounds=[far,far],geometry=True,role_state='EXACT_CURRENT_VALID_RAW_ROLE',proved_role=role)
            known=dict(identity='later',method='horizontal',bounds=[far,far],role=role,proof_id='a'*64,role_scope='CURRENT_CONDITIONAL_VALID_RAW_HORIZONTAL',formal=None)
            inv={'schema':'GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','score_authority':False,
                 'actual_global_first_obstacle_verified':False,'snapshot_id':d['snapshot_id'],'instrument_id':d['instrument_id'],'period':'D1',
                 'current_market_label':d['current_market_label'],'source_frame_sha256':'fixed','raw_geometry_in_memory':[raw],'known_geometry':[known]}
            with self.subTest(side=side,strategy=d['strategy']):
                d['nearest_known_local_obstacle']=known_local_obstacle(rows=[dict(identity='untransported-overlap',method='horizontal',lower=close-.2,upper=close+.2,geometry=True,anchor=True,role_verified=True,stars=3,role=role)],direction=side,entry=close,atr=2.)
                self.assertEqual(d['nearest_known_local_obstacle']['status'],'OVERLAPPING_KNOWN_LOCAL_OBSTACLE')
                d['conditional_plan']=build(d)
                d['known_seven_path_reference']=calculate(d,inv)
                self.assertTrue(verify_owner_reference(d,compact_reference_inventory(inv),'fixed'))
                local=g_stage_entry_edge_comparison(d)
                self.assertTrue(local)
                distinct=[x for x in local if x['reference_entry']!=close]
                self.assertTrue(distinct)
                self.assertTrue(all(x['entry_known_subset_gross_RR'] is None for x in distinct),distinct)
                h=dict(candidate_id=d['candidate_id'],snapshot_id=d['snapshot_id'],source_daily_frame_sha256='a'*64,source_receipts_sha256='b'*64,evaluation_last_daily='2024-01-04')
                for edge in (far,close+sign*.5):
                    h['known_combined_layout_paths']=_path_references(d,[dict(role=role,period='W1',method='horizontal',bounds=[edge,edge])],h,'fixed')
                    d['higher_obstacle_diagnostic']=h
                    combined=g_cross_period_entry_comparison(d)
                    self.assertEqual(len(local),len(combined))
                    self.assertTrue(all(x['combined_known_subset_gross_RR'] is None and x['net_RR'] is None and x['score_authority'] is False for x in combined))
                print('OBSERVED_OVERLAP_DISTINCT_LAYOUT',d['strategy'],side,len(distinct))

    def test_complete_exact_overlap_members_reidentified_for_entry_only(self):
        """A different entry can use current role geometry only after all
        original close-overlap members independently match retained inventory."""
        from copy import deepcopy
        for side in ('long','short'):
            sign=1 if side=='long' else -1
            d=prior.PaE4EntryPriority().example(side)
            role='resistance'if sign==1 else'support'
            close=d['reference_current_close']
            e2=next(x['reference_price']for x in d['conditional_plan']['reference_entry_paths']if x['path']=='E2')
            half=abs(e2-close)/4;far=e2+sign*2.
            self.assertGreater(sign*(e2-close),0)
            bounds=[close-half,close+half]
            def close_row(i,b):
                return dict(identity=i,method='horizontal',lower=b[0],upper=b[1],geometry=True,anchor=True,role_verified=True,stars=3,role=role)
            d['nearest_known_local_obstacle']=known_local_obstacle(rows=[close_row('overlap-1',bounds),close_row('overlap-2',bounds)],direction=side,entry=close,atr=2.)
            d['conditional_plan']=build(d)
            self.assertEqual(len(d['conditional_plan']['known_local_obstacle']['overlap_members']),2)
            rows=[];known=[]
            for i,b in [('overlap-1',bounds),('overlap-2',bounds),('later',[far,far])]:
                key=('horizontal',i,'v1',('anchor',))
                rows.append(dict(identity=key,method='horizontal',bounds=b,geometry=True,role_state='EXACT_CURRENT_VALID_RAW_ROLE',proved_role=role))
                known.append(dict(identity=key,method='horizontal',bounds=b,role=role,proof_id=('a'if i=='overlap-1'else'b'if i=='overlap-2'else'c')*64,
                    role_scope='CURRENT_CONDITIONAL_VALID_RAW_HORIZONTAL',formal=None))
            inv={'schema':'GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','score_authority':False,
                 'actual_global_first_obstacle_verified':False,'snapshot_id':d['snapshot_id'],'instrument_id':d['instrument_id'],'period':'D1','current_market_label':d['current_market_label'],
                 'source_frame_sha256':'fixed','raw_geometry_in_memory':rows,'known_geometry':known}
            # Missing one original overlap is still unresolved, even when
            # its twin exactly matches at the same price.
            partial={**inv,'raw_geometry_in_memory':rows[1:],'known_geometry':known[1:]}
            r=calculate(d,partial);self.assertNotIn('close_overlap_reconciliation',r)
            self.assertEqual(next(x for x in r['paths']if x['path']=='E2')['status'],'CLOSE_BOUND_NEARER_EDGE_MISSING_NO_SCENARIO')
            wrong=[close-half/2,close+half/2]
            duplicate={**inv,'raw_geometry_in_memory':rows+[{**rows[0],'identity':('horizontal','overlap-1','v2',('anchor',)),'bounds':wrong}],
                'known_geometry':known+[{**known[0],'identity':('horizontal','overlap-1','v2',('anchor',)),'bounds':wrong}]}
            self.assertNotIn('close_overlap_reconciliation',calculate(d,duplicate))
            d['known_seven_path_reference']=calculate(d,inv);r=d['known_seven_path_reference']
            self.assertEqual(len(r['close_overlap_reconciliation']['members']),2)
            self.assertTrue(verify_owner_reference(d,compact_reference_inventory(inv),'fixed'))
            with self.assertRaisesRegex(ValueError,'KNOWN_SEVEN_PATH_REPORT_REPLAY'):
                verify_owner_reference(d,compact_reference_inventory(partial),'fixed')
            e=next(x for x in r['paths']if x['path']=='E2')
            self.assertGreater(e['gross_scenario_RR'],0)
            self.assertEqual(e['nearest_known_raw_edge'],far)
            # Close E1 remains overlap; unexecuted future entry is distinct.
            self.assertEqual(r['e1_signal_close_reference']['status'],'CLOSE_BOUND_EDGE_DISCREPANCY_NO_TARGET')
            local=g_stage_entry_edge_comparison(d);self.assertEqual(len(local),len(r['paths']))
            h=dict(candidate_id=d['candidate_id'],snapshot_id=d['snapshot_id'],source_daily_frame_sha256='a'*64,source_receipts_sha256='b'*64,evaluation_last_daily='2024-01-04')
            edge=e2+sign*1.
            h['known_combined_layout_paths']=_path_references(d,[dict(role=role,period='W1',method='horizontal',bounds=[edge,edge])],h,'fixed')
            d['higher_obstacle_diagnostic']=h
            comp=g_cross_period_entry_comparison(d);self.assertEqual(len(comp),len(local))
            q=next(x for x in comp if x['path']=='E2')
            self.assertGreater(q['combined_known_subset_gross_RR'],0);self.assertLess(q['combined_known_subset_gross_RR'],e['gross_scenario_RR'])
            self.assertIsNone(q['net_RR']);self.assertIsNone(q['global_first_obstacle']);self.assertFalse(q['score_authority'])
            bad=deepcopy(d);bad['nearest_known_local_obstacle'].pop('overlap_members')
            bad['conditional_plan']=build(bad)
            self.assertNotIn('close_overlap_reconciliation',calculate(bad,inv))
            print('EXACT_COMPLETE_OVERLAP_REIDENTIFICATION',side,2,e['gross_scenario_RR'],q['combined_known_subset_gross_RR'])
