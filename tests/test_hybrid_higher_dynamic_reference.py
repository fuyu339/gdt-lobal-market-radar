from unittest import TestCase
from src.research_simplified.hybrid_higher_hypothetical_corridor import conditional_dynamic_reference,digest

class HigherDynamicReference(TestCase):
    def test_mirrored_closer_bound_and_overlap(self):
        for side in ('long','short'):
            sign=1 if side=='long' else -1
            path={'path':'ZONE','reference_entry':100.,'nearest_known_edge':100.+4*sign,
                  'reference_stop':100.-2*sign,'risk_distance':2.,'known_subset_buffered_target':100.+3.5*sign,
                  'gross_scenario_RR':1.75}
            key=('W1','x')
            p={key:{'nominal_higher_sha256':'f'}}
            n={'period':'W1','dynamic_scope':'SYNTHETIC_D1_NESTED_W1_COMPLETE_END_CLOCK_DIRECTION_ONLY',
               'higher_frame_sha256':'f','dynamic_role_proofs_in_memory':p,
               'nested_role_binding_sha256':digest(sorted(p.items())),
               'dynamic_receipts_in_memory':{key:{'method':'channel','disposition':'VERIFIED_AUXILIARY',
                 'geometry':(100.+2*sign,100.+2*sign),'current_role':'resistance'if sign==1 else 'support'}},
               'graph':{'nodes':{}}}
            p[key]['nominal_receipt_sha256']=digest(n['dynamic_receipts_in_memory'][key])
            n['nested_role_binding_sha256']=digest(sorted(p.items()))
            q=conditional_dynamic_reference(path,side,n,reference_sha256='r')
            self.assertEqual(q['conditional_nearest_observed_point'],100.+2*sign)
            self.assertEqual(q['conditional_gross_RR_ceiling'],.75)
            self.assertEqual(q['conditional_buffered_price_ceiling'],100.+1.5*sign)
            self.assertIsNone(q['effective_target']);self.assertIsNone(q['gross_RR'])
            self.assertIsNone(q['net_RR']);self.assertTrue(q['unknown_nearer_possible'])
            n['dynamic_receipts_in_memory'][key]['geometry']=(100.,100.)
            self.assertIsNone(conditional_dynamic_reference(path,side,n,reference_sha256='r'))
            p[key]['nominal_receipt_sha256']=digest(n['dynamic_receipts_in_memory'][key])
            n['nested_role_binding_sha256']=digest(sorted(p.items()))
            q=conditional_dynamic_reference(path,side,n,reference_sha256='r')
            self.assertTrue(q['overlap']);self.assertIsNone(q['conditional_gross_RR_ceiling'])
            p[key]['nominal_higher_sha256']='wrong'
            self.assertIsNone(conditional_dynamic_reference(path,side,n,reference_sha256='r'))
