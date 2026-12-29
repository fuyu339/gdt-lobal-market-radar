import unittest
from test_hybrid_conditional_plan import fixture
from src.research_simplified.hybrid_conditional_plan import build
from src.research_simplified.hybrid_layout_diagnostics import summarize,classify
class LayoutDiagnostics(unittest.TestCase):
    def test_watch_not_model_protection(self):
        rows=[]
        for k in ('G1','G5'):
            d=fixture(k);d['conditional_plan']=build(d);rows.append(d)
        s=summarize(rows); self.assertEqual(s['by_strategy']['G1']['protection'],{'PROVISIONAL_WATCH_BOUNDARY_ONLY':1})
        self.assertEqual(s['by_strategy']['G5']['protection'],{'CONDITIONAL_MODEL_PROTECTION':1})
        self.assertEqual(s['by_strategy']['G1']['global_target'],{'UNKNOWN':1})
        self.assertFalse(s['price_values_exported'])
    def test_tamper_plan_and_edge_never_target(self):
        d=fixture('G5');d['conditional_plan']=build(d);d['conditional_plan']['conditional_model_protection']=99.
        self.assertEqual(classify(d)['protection'],'UNKNOWN')
        d['seven_obstacle_diagnostic']={'candidate_id':'c','snapshot_id':'s','M5':'LOCKED','score_authority':False,'scope':'CURRENT_SEVEN_METHOD_KNOWN_LOCAL_GEOMETRY_ONLY','global_first_obstacle':None,'unknown_nearer_possible':True,'known_local_nearest_edge':103.,'local_corridor':{'reason':'POSSIBLE_NEARER_TIE_OR_FUSION_COMPONENT_INFLUENCE_RETAINS_UNKNOWN'}}
        self.assertEqual(classify(d)['local_obstacle'],'KNOWN_RAW_EDGE_FUSION_UNRESOLVED')
        self.assertEqual(classify(d)['global_target'],'UNKNOWN')
    def test_sealed_explicit_unknown_PA_and_wrong_scope(self):
        d=fixture('PA')
        # Shape and role prove the observation zone, but no model stop.
        d['conditional_model_protection']=None
        d['conditional_plan']=build(d)
        self.assertEqual(classify(d)['layout'],'OBSERVATION_ZONE')
        self.assertEqual(classify(d)['reason'],'PA_PATTERN_PROVED_PROTECTION_UNPROVED')
        self.assertEqual(classify(d)['protection'],'UNKNOWN')
        self.assertEqual(classify(d)['global_target'],'UNKNOWN')
        d['conditional_plan']['reason']='PA_FROZEN_LIMIT_REFERENCE_PATHS_ONLY_GLOBAL_TARGET_COST_AND_FILL_UNPROVED'
        self.assertEqual(classify(d)['reason'],'PLAN_ABSENT_OR_UNBOUND')
        d['publication']='INVALID';d['conditional_plan']=build(d)
        self.assertEqual(classify(d)['reason'],'PLAN_ABSENT_OR_UNBOUND')
    def test_missing_ownership_sealed_without_promoting_layout(self):
        d=fixture('G1');d['stage_proof_ownership']['candidate_id']='wrong'
        p=build(d);d['conditional_plan']=p
        self.assertEqual(classify(d)['reason'],'SAME_EVENT_OWNERSHIP_OR_LAYOUT_UNPROVED')
        self.assertEqual(classify(d)['layout'],'SEALED_LAYOUT_UNKNOWN')
        self.assertEqual(classify(d)['protection'],'UNKNOWN')
        self.assertIsNone(p['conditional_model_protection']);self.assertIsNone(p['reference_RR'])
