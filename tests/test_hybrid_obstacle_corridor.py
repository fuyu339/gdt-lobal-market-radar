import unittest
from collections import Counter
from src.research_simplified.hybrid_obstacle_corridor import audit,make_graph
from src.production.structure.calculation import METHODS
def r(method,id,lo,hi,geometry=True):return {'method':method,'identity':(method,id),'bounds':[lo,hi],'geometry':geometry}
def coverage(rows,missing=None):
    counts=Counter(x['method']for x in rows)
    return {m:{'raw_geometry_universe_complete':m!=missing,'raw_geometry_count':counts[m],'independent_geometry_anchor_count':sum(q['method']==m and q['geometry'] for q in rows)}for m in METHODS}
class CorridorTest(unittest.TestCase):
    def test_disconnected_local_raw_bound_never_formal(self):
        s=r('horizontal','a',103.,103.2);raw=[s,r('gap','far',110.,110.5),r('fibonacci','behind',94.,94.)]
        z=audit(period='H4',entry=100.,direction='long',atr=2.,raw=raw,coverage=coverage(raw),selected=s,stop=98.)
        self.assertTrue(z['local_corridor_closed']);self.assertEqual(z['outside_conservative_component_raw_count'],2);self.assertEqual(z['conditional_local_raw_space_upper_distance'],3.);self.assertEqual(z['conditional_local_raw_space_to_model_risk_upper'],1.5)
        self.assertIsNone(z['effective_target']);self.assertIsNone(z['reference_RR']);self.assertEqual(z['formal_exclusions_added'],0)
    def test_outside_direct_can_still_affect_fusion(self):
        s=r('horizontal','a',103.,103.2);raw=[s,r('gap','near_external',103.4,103.5)]
        z=audit(period='D1',entry=100.,direction='long',atr=2.,raw=raw,coverage=coverage(raw),selected=s)
        self.assertEqual(z['outside_direct_raw_count'],1);self.assertEqual(z['outside_conservative_component_raw_count'],0);self.assertFalse(z['local_corridor_closed']);self.assertIsNone(z['conditional_local_raw_space_upper_distance'])
        wrong=make_graph('D1',2.,[s],True);x=audit(period='D1',entry=100.,direction='long',atr=2.,raw=raw,coverage=coverage(raw),selected=s,graph=wrong)
        self.assertEqual(x['reason'],'LOCAL_D02_GRAPH_SOURCE_OR_CONTENT_MISMATCH')
    def test_terminal_direct_ineligible_kept_for_fusion(self):
        s={**r('horizontal','selected',103.,103.2),'role_state':'EXACT_CURRENT_VALID_RAW_ROLE','proved_role':'resistance'}
        terminal={**r('horizontal','terminal',102.8,102.9),'role_state':'EXACT_CURRENT_TERMINAL_EXPIRED'}
        lowstar={**r('horizontal','lowstar',103.4,103.5),'role_state':'EXACT_CURRENT_VALID_ROLE_BELOW_STAR_GATE','proved_role':'resistance'}
        aux={**r('density','aux',105.5,105.6),'role_state':'RAW_ROLE_UNKNOWN_AUXILIARY_NOT_INDEPENDENT_OBSTACLE'}
        raw=[s,terminal,lowstar,aux]
        z=audit(period='H4',entry=100.,direction='long',atr=2.,raw=raw,coverage=coverage(raw),selected=s)
        self.assertTrue(z['direct_corridor_role_closed']);self.assertFalse(z['local_corridor_closed'])
        self.assertEqual(z['direct_corridor_role_counts_by_method']['horizontal']['DIRECT_INELIGIBLE_TERMINAL'],1)
        self.assertEqual(z['possible_component_member_reasons_by_method']['horizontal']['DIRECT_INELIGIBLE_BELOW_STAR'],1)
        self.assertGreaterEqual(z['direct_ineligible_still_possible_fusion_count'],2)
        self.assertEqual(z['formal_exclusions_added'],0);self.assertIsNone(z['reference_RR'])
        raw.append({**r('fibonacci','unproved',101.,101.),'role_state':'NO_INDEPENDENT_CURRENT_ROLE_PROOF'})
        z=audit(period='H4',entry=100.,direction='long',atr=2.,raw=raw,coverage=coverage(raw),selected=s)
        self.assertFalse(z['direct_corridor_role_closed']);self.assertEqual(z['direct_corridor_role_counts_by_method']['fibonacci']['NO_INDEPENDENT_CURRENT_ROLE_PROOF'],1)
    def test_fib_context_never_relabels_legacy_geometry(self):
        s=r('horizontal','a',103.,103.2);raw=[s];cov=coverage(raw,missing='fibonacci')
        cov['fibonacci']['fibonacci_context']={'status':'PROVED_ABSENT_FIB_CONTEXT_INELIGIBLE_ONLY','eligible_context_geometry_complete':True,'candidate_only':True,'formal':None,'legacy_geometry_complete':False,'proved_context_ineligible_absent_count':1,'missing_expected_count':1}
        x=audit(period='D1',entry=100.,direction='long',atr=2.,raw=raw,coverage=cov,selected=s)
        self.assertFalse(x['raw_geometry_complete']);self.assertTrue(x['eligible_context_geometry_complete']);self.assertTrue(x['local_corridor_closed']);self.assertEqual(x['formal_exclusions_added'],0)
    def test_missing_or_nearer_remains_unknown_and_short_symmetry(self):
        s=r('horizontal','a',96.8,97.);raw=[s,r('density','near',98.5,99.)]
        q=audit(period='D1',entry=100.,direction='short',atr=2.,raw=raw,coverage=coverage(raw),selected=s,stop=102.)
        self.assertFalse(q['local_corridor_closed']);self.assertLessEqual(q['necessary_possible_distance_lower_bound'],1.)
        x=audit(period='D1',entry=100.,direction='short',atr=2.,raw=[s],coverage=coverage([s],missing='fibonacci'),selected=s)
        self.assertFalse(x['raw_geometry_complete']);self.assertIsNone(x['outside_conservative_component_raw_count'])
        y=audit(period='D1',entry=100.,direction='short',atr=2.,raw=[s],coverage=coverage([s]),selected=s,stop=102.)
        self.assertTrue(y['local_corridor_closed']);self.assertEqual(y['conditional_local_raw_space_to_model_risk_upper'],1.5)
if __name__=='__main__':unittest.main()
