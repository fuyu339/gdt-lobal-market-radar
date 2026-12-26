import copy
import unittest
from src.research_simplified.hybrid_obstacle_corridor import audit,make_graph
from test_hybrid_obstacle_corridor import r,coverage

class CorridorBindingBlockers(unittest.TestCase):
    def call(self,rows,selected,graph=None):
        return audit(period='H4',entry=100.,direction='long',atr=2.,raw=rows,
                     coverage=coverage(rows),selected=selected,graph=graph,stop=98.)

    def test_selected_identity_does_not_transfer_changed_price_or_role(self):
        s={**r('horizontal','a',103.,103.2),'role_state':'EXACT_CURRENT_VALID_RAW_ROLE','proved_role':'resistance'}
        self.assertEqual(self.call([s],{**s,'bounds':[104.,104.2]})['reason'],'SELECTED_LOCAL_RAW_GEOMETRY_BINDING_UNKNOWN')
        self.assertEqual(self.call([s],{**s,'role':'support'})['reason'],'SELECTED_LOCAL_RAW_ROLE_BINDING_UNKNOWN')
        result=self.call([s],{**s,'role':'resistance'})
        self.assertTrue(result['local_corridor_closed'])
        self.assertIsNone(result['reference_RR'])

    def test_mutated_unsigned_indexes_cannot_pass(self):
        s=r('horizontal','a',103.,103.2);raw=[s,r('gap','far',110.,110.)]
        original=make_graph('H4',2.,raw,True)
        for mutate in ('membership','width'):
            graph=copy.deepcopy(original)
            if mutate=='membership':
                graph['component_by_member_role'].pop(next(iter(graph['component_by_member_role'])))
            else:
                graph['overwidth_keys']=(next(iter(graph['component_by_member_role']))[0],)
            ans=self.call(raw,s,graph)
            self.assertEqual(ans['reason'],'LOCAL_D02_GRAPH_INDEX_OR_COMPONENT_BINDING_UNKNOWN')
            self.assertFalse(ans['local_corridor_closed'])
            self.assertIsNone(ans['effective_target'])

    def test_reason_partition_preserves_direct_ineligible_fusion(self):
        s={**r('horizontal','a',104.,104.2),'role_state':'EXACT_CURRENT_VALID_RAW_ROLE','proved_role':'resistance'}
        terminal={**r('horizontal','terminal',104.4,104.5),'role_state':'EXACT_CURRENT_TERMINAL_EXPIRED'}
        unknown=r('density','at_entry',99.9,100.1)
        out=self.call([s,terminal,unknown],s)
        b=out['corridor_fusion_blockers']
        self.assertEqual(b['selected_component_other_member_count'],1)
        self.assertEqual(b['other_intersecting_component_count'],1)
        self.assertEqual(b['other_component_entry_overlap_count'],1)
        self.assertEqual(b['impacted_direct_ineligible_member_count'],1)
        self.assertEqual(b['impacted_unproved_role_member_count'],1)
        self.assertFalse(out['local_corridor_closed'])
        self.assertIsNone(out['reference_RR'])
        self.assertIsNone(out['effective_target'])

    def test_singleton_closure_keeps_global_unknown(self):
        s=r('horizontal','a',103.,103.2)
        out=self.call([s],s);b=out['corridor_fusion_blockers']
        self.assertTrue(out['local_corridor_closed'])
        self.assertEqual(b['selected_component_other_member_count'],0)
        self.assertFalse(b['global_scope_verified'])
        self.assertFalse(out['score_authority'])
        self.assertIsNone(out['net_RR'])

    def test_overwidth_single_member_cannot_close_corridor(self):
        s=r('horizontal','wide',103.,106.)
        out=self.call([s],s)
        b=out['corridor_fusion_blockers']
        self.assertEqual(b['selected_component_other_member_count'],0)
        self.assertEqual(b['selected_component_overwidth_member_count'],1)
        self.assertTrue(b['selected_raw_overwidth'])
        self.assertFalse(out['local_corridor_closed'])
        self.assertIsNone(out['conditional_local_raw_space_to_model_risk_upper'])
