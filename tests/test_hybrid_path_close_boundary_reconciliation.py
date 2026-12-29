"""Prospective path first obstacle at the exact known raw close edge."""
import unittest
from tests import test_hybrid_pa_e4_entry_priority as prior
from src.research_simplified.hybrid_conditional_plan import build,known_local_obstacle
from src.research_simplified.hybrid_known_seven_path_reference import calculate,compact_reference_inventory,verify_owner_reference,g_stage_entry_edge_comparison
from src.research_simplified.hybrid_higher_obstacles import _path_references,g_cross_period_entry_comparison

class PathCloseBoundary(unittest.TestCase):
    def test_mirrored_e2_missing_entry_edge_and_tie(self):
        for side in ('long','short'):
            sign=1 if side=='long' else -1
            d=prior.PaE4EntryPriority().example(side);role='resistance'if sign==1 else'support'
            anchor=d['reference_current_close']
            entry=next(x['reference_price']for x in d['conditional_plan']['reference_entry_paths']if x['path']=='E2')
            self.assertGreater(sign*(entry-anchor),0)
            far=entry+sign*3.
            raw=dict(identity='later',method='horizontal',bounds=[far,far],geometry=True,role_state='EXACT_CURRENT_VALID_RAW_ROLE',proved_role=role)
            known=dict(identity='later',method='horizontal',bounds=[far,far],role=role,proof_id='a'*64,role_scope='CURRENT_CONDITIONAL_VALID_RAW_HORIZONTAL',formal=None)
            inv={'schema':'GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','score_authority':False,'actual_global_first_obstacle_verified':False,'snapshot_id':d['snapshot_id'],'instrument_id':d['instrument_id'],'period':'D1','current_market_label':d['current_market_label'],'source_frame_sha256':'fixed','raw_geometry_in_memory':[raw],'known_geometry':[known]}
            def local_row(identity,edge):
                return dict(identity=identity,method='horizontal',lower=edge,upper=edge,geometry=True,anchor=True,role_verified=True,stars=3,role=role)
            for kind,edge in [('touch_unique',entry),('tied_ahead',entry+sign*1.)]:
                with self.subTest(side=side,kind=kind):
                    old=[local_row('first',edge)]
                    if kind=='tied_ahead':old.append(local_row('second',edge))
                    d['nearest_known_local_obstacle']=known_local_obstacle(rows=old,direction=side,entry=anchor,atr=2.)
                    d['conditional_plan']=build(d);d['known_seven_path_reference']=calculate(d,inv)
                    local=next(x for x in d['known_seven_path_reference']['paths']if x['path']=='E2')
                    self.assertIsNone(local['gross_scenario_RR'])
                    self.assertEqual(local['status'],'CLOSE_BOUND_NEARER_EDGE_MISSING_NO_SCENARIO')
                    self.assertTrue(verify_owner_reference(d,compact_reference_inventory(inv),'fixed'))
                    self.assertEqual(len(g_stage_entry_edge_comparison(d)),len(d['conditional_plan']['reference_entry_paths']))
                    h=dict(candidate_id=d['candidate_id'],snapshot_id=d['snapshot_id'],source_daily_frame_sha256='a'*64,source_receipts_sha256='b'*64,evaluation_last_daily='2024-01-02')
                    for higher in [far,edge,entry+sign*.5]:
                        h['known_combined_layout_paths']=_path_references(d,[dict(role=role,period='W1',method='horizontal',bounds=[higher,higher])],h,'fixed')
                        d['higher_obstacle_diagnostic']=h
                        rows=g_cross_period_entry_comparison(d)
                        self.assertEqual(len(rows),len(d['conditional_plan']['reference_entry_paths']))
                        combined=next(x for x in rows if x['path']=='E2')
                        if kind=='tied_ahead' and higher==entry+sign*.5:self.assertGreater(combined['combined_known_subset_gross_RR'],0)
                        else:self.assertIsNone(combined['combined_known_subset_gross_RR'])
                        self.assertIsNone(combined['net_RR']);self.assertFalse(combined['score_authority'])
                    print('PROSPECTIVE_ENTRY_EDGE',side,kind,local['status'])
