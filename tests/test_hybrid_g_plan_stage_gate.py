import unittest
from copy import deepcopy
from tests.test_hybrid_dynamic_g3456_connection import TestDynamicState
from src.research_simplified.hybrid_conditional_plan import build
from src.research_simplified.hybrid_math import digest


class GPlanStageGate(unittest.TestCase):
    def test_exact_stage_surviving_prefix_required_for_conditional_paths(self):
        _,details=TestDynamicState().run_unit()
        self.assertEqual(len(details),1)
        d=details[0]
        p=build(d)
        self.assertEqual(p,d['conditional_plan'])
        self.assertIsNotNone(p['conditional_model_protection'])
        self.assertTrue(p['reference_entry_paths'])
        self.assertIsNone(p['reference_RR'])
        self.assertIsNone(p['effective_target'])
        variants=[]
        bad=deepcopy(d);bad['conditional_g_stage_layout']=None;variants.append(bad)
        bad=deepcopy(d);q=bad['conditional_g_stage_layout'];q['next_layout_state']='SECOND_RETEST_D_ALREADY_OBSERVED'
        q['receipt_sha256']=digest({k:v for k,v in q.items()if k!='receipt_sha256'});variants.append(bad)
        bad=deepcopy(d);o=bad['stage_proof_ownership'];token=o['atoms']['protection_valid'][0]
        e=token['observation_material']['evidence'];e['post_B_prefix'][0][3]=float(e['frozen_model_stop']).hex()
        token['observation']=digest(token['observation_material'])
        o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'});variants.append(bad)
        for b in variants:
            plan=build(b)
            self.assertEqual(plan['reason'],'G_FROZEN_STAGE_PROTECTION_REPLAY_UNPROVED')
            self.assertEqual(plan['reference_entry_paths'],[])
            self.assertIsNone(plan['conditional_model_protection'])
            self.assertIsNone(plan['reference_RR'])
            self.assertFalse(plan['score_authority'])
        print('G_STAGE_PLAN_SURVIVAL_GATE',len(p['reference_entry_paths']),len(variants),'withheld')


if __name__=='__main__':unittest.main()
