import unittest
from src.research_simplified.hybrid_conditional_plan import build,known_local_obstacle,conditional_entry_edge_relation
from test_hybrid_conditional_plan import fixture
class TestConditionalEdgeRelation(unittest.TestCase):
    def edge(self,edge,d='long'):
        return known_local_obstacle(rows=[dict(identity='z',geometry=True,anchor=True,role_verified=True,
           role='resistance'if d=='long'else'support',method='horizontal',stars=3,lower=edge,upper=edge)],
           direction=d,entry=100.,atr=2.)
    def test_verified_pa_path_crossing_is_not_a_target(self):
        d=fixture();d['reference_current_close']=100.
        # E5 102.09 (behind edge), E6 101.5 (at), E7 100.91 (ahead).
        d['nearest_known_local_obstacle']=self.edge(101.5)
        p=build(d);q=p['conditional_entry_edge_relation']
        self.assertEqual(q['relations'],{'E5':'KNOWN_RAW_EDGE_BEHIND','E6':'KNOWN_RAW_EDGE_AT_ENTRY','E7':'KNOWN_RAW_EDGE_AHEAD'})
        self.assertEqual(q['future_edge_stability'],'UNKNOWN')
        for k in ('actual_fill','effective_target','reference_RR','formal_trade_eligible'):self.assertIsNone(q[k])
        self.assertIsNone(p['reference_RR']);self.assertFalse(q['score_authority'])
    def test_early_zone_mirror_requires_full_conditional_risk(self):
        d=fixture('G5');d['reference_current_close']=100.;d['nearest_known_local_obstacle']=self.edge(101.)
        p=build(d);self.assertEqual(p['conditional_entry_edge_relation']['relations'],{'lower_zone_boundary':'KNOWN_RAW_EDGE_AHEAD','upper_zone_boundary':'KNOWN_RAW_EDGE_AT_ENTRY'})
        q={'conditional_model_protection':102.,'observation_zone':[99.,101.],'conditional_risk_distance_range':[1.,3.]}
        a=conditional_entry_edge_relation(known=self.edge(99.,'short'),plan=q,strategy='G6',direction='short')
        self.assertEqual(a['relations'],{'lower_zone_boundary':'KNOWN_RAW_EDGE_AT_ENTRY','upper_zone_boundary':'KNOWN_RAW_EDGE_AHEAD'})
        q['conditional_model_protection']=100.
        self.assertIsNone(conditional_entry_edge_relation(known=self.edge(99.,'short'),plan=q,strategy='G6',direction='short'))
    def test_no_edge_no_fill_assumption(self):
        d=fixture();p=build(d);self.assertNotIn('conditional_entry_edge_relation',p)
        d=fixture('G1');d['reference_current_close']=100.;d['nearest_known_local_obstacle']=self.edge(101.)
        self.assertNotIn('conditional_entry_edge_relation',build(d))
