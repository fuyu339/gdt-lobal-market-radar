"""Signal-close E1 retains independently known earlier obstacle evidence."""
import unittest
from tests import test_hybrid_pa_e4_entry_priority as prior
from src.research_simplified.hybrid_conditional_plan import build,known_local_obstacle
from src.research_simplified.hybrid_known_seven_path_reference import calculate
from src.research_simplified.hybrid_higher_obstacles import _path_references


class E1CloseEdgeReconciliation(unittest.TestCase):
    def test_mirrored_missing_nearer_or_tied_signal_close_edge_remains_unknown(self):
        for direction in ('long','short'):
            sign=1 if direction=='long'else -1
            d=prior.PaE4EntryPriority().example(direction)
            anchor=d['reference_current_close'];opp='resistance'if sign==1 else'support'
            near=anchor+2*sign;far=anchor+4*sign
            raw=dict(identity='far',method='horizontal',bounds=[far,far],geometry=True,
                     role_state='EXACT_CURRENT_VALID_RAW_ROLE',proved_role=opp)
            known=dict(identity='far',method='horizontal',bounds=[far,far],role=opp,proof_id='a'*64,
                       role_scope='CURRENT_CONDITIONAL_VALID_RAW_HORIZONTAL',formal=None)
            inv=dict(schema='GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1',M5='LOCKED',publication='BLOCKED_PRIVATE_ONLY',
                score_authority=False,actual_global_first_obstacle_verified=False,snapshot_id=d['snapshot_id'],
                instrument_id=d['instrument_id'],period='D1',current_market_label=d['current_market_label'],
                source_frame_sha256='fixed',raw_geometry_in_memory=[raw],known_geometry=[known])
            close_row=dict(identity='prior',geometry=True,anchor=True,role_verified=True,method='horizontal',
                           stars=3,lower=near,upper=near,role=opp)
            for state in ('unique','tied','overlap'):
                with self.subTest(direction=direction,state=state):
                    old=[close_row]
                    if state=='tied':old=old+[{**close_row,'identity':'prior2'}]
                    if state=='overlap':old=[{**close_row,'lower':anchor,'upper':anchor}]
                    d['nearest_known_local_obstacle']=known_local_obstacle(rows=old,direction=direction,entry=anchor,atr=2.)
                    d['conditional_plan']=build(d)
                    d['known_seven_path_reference']=calculate(d,inv)
                    local=d['known_seven_path_reference']['e1_signal_close_reference']
                    self.assertIsNone(local['known_subset_buffered_target'])
                    h=dict(source_daily_frame_sha256='a'*64,source_receipts_sha256='b'*64,evaluation_last_daily='2024-01-02')
                    def combined(edge):
                        return _path_references(d,[dict(role=opp,method='horizontal',period='W1',bounds=[edge,edge])],h,'fixed')['e1_signal_close_reference']
                    self.assertIsNone(combined(near)['known_subset_buffered_target'])
                    close=combined(anchor+sign)
                    self.assertEqual(close['known_subset_buffered_target'],None if state=='overlap' else anchor+.9*sign)
                    self.assertIsNone(close['actual_first_quote'])
                    self.assertIsNone(close['gross_scenario_RR'])
                    self.assertIsNone(close['net_RR'])
                    self.assertFalse(close['score_authority'])
                    print('E1_CLOSE_EDGE_RECONCILE',direction,state,local['status'],close['status'],close['known_subset_buffered_target'])
