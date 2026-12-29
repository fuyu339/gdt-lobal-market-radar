import copy
import unittest
from test_hybrid_obstacle_corridor import r,coverage
from test_hybrid_conditional_plan import fixture
from src.research_simplified.hybrid_layout_diagnostics import summarize
from src.research_simplified.hybrid_obstacle_corridor import audit

class LayoutCorridorSummary(unittest.TestCase):
    def event(self,rows):
        d=fixture('G5')
        q={'candidate_id':d['candidate_id'],'snapshot_id':d['snapshot_id'],
           'M5':'LOCKED','score_authority':False,'scope':'CURRENT_SEVEN_METHOD_KNOWN_LOCAL_GEOMETRY_ONLY',
           'global_first_obstacle':None,'unknown_nearer_possible':True,'known_local_nearest_edge':104.}
        q['local_corridor']=audit(period='H4',entry=100.,direction='long',atr=2.,raw=rows,
                                  coverage=coverage(rows),selected=rows[0],stop=98.)
        d['seven_obstacle_diagnostic']=q
        return d
    def test_nonexclusive_counts_and_missing_denominator(self):
        s={**r('horizontal','a',104.,104.2),'role_state':'EXACT_CURRENT_VALID_RAW_ROLE','proved_role':'resistance'}
        t={**r('horizontal','terminal',104.4,104.5),'role_state':'EXACT_CURRENT_TERMINAL_EXPIRED'}
        u=r('density','at_entry',99.9,100.1)
        d=self.event([s,t,u]); absent=fixture('G5')
        result=summarize([d,copy.deepcopy(d),absent]);g=result['by_strategy']['G5']
        self.assertEqual(g['corridor_blocker_coverage'],{'BOUND_LOCAL_GEOMETRY_DIAGNOSTIC_ONLY':2,'NOT_BOUND_OR_NOT_COMPUTED':1})
        self.assertEqual(g['corridor_blocker_candidate_counts']['selected_component_other_member_count'],2)
        self.assertEqual(g['corridor_blocker_member_occurrences']['impacted_direct_ineligible_member_count'],2)
        self.assertEqual(g['global_target'],{'UNKNOWN':3})
        self.assertFalse(result['price_values_exported'])
    def test_singleton_zero_distinct_from_absent_and_no_target(self):
        d=self.event([r('horizontal','a',104.,104.2)])
        g=summarize([d])['by_strategy']['G5']
        self.assertEqual(g['corridor_blocker_candidate_counts']['other_intersecting_component_count'],0)
        self.assertEqual(g['corridor_reason'],{'LOCAL_RAW_CORRIDOR_CLOSED_IF_SELECTED_RAW_RETAINED_GLOBAL_FUSION_ROLE_AND_TARGET_UNKNOWN':1})
        self.assertEqual(g['global_target'],{'UNKNOWN':1})
    def test_tampered_counts_and_cross_event_not_promoted(self):
        d=self.event([r('horizontal','a',104.,104.2)])
        q=d['seven_obstacle_diagnostic'];q['local_corridor']['corridor_fusion_blockers']['selected_component_other_member_count']=33
        g=summarize([d])['by_strategy']['G5']
        self.assertEqual(g['corridor_reason'],{'CORRIDOR_FUSION_BLOCKER_METADATA_UNBOUND':1})
        self.assertEqual(g['corridor_blocker_candidate_counts'],{})
        q['snapshot_id']='not-same'
        self.assertEqual(summarize([d])['by_strategy']['G5']['corridor_reason'],{'NO_BOUND_LOCAL_DIAGNOSTIC':1})
