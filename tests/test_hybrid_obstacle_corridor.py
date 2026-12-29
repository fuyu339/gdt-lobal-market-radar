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
    def test_reallocated_coverage_count_cannot_close_corridor(self):
        selected=r('horizontal','selected',103.,103.2)
        far=r('gap','far',110.,110.5)
        raw=[selected,far]
        cov=coverage(raw)
        # Total and independently claimed anchor count remain two, yet the
        # supplied gap cannot stand in for the declared missing trendline.
        cov['gap'].update(raw_geometry_count=0,independent_geometry_anchor_count=0)
        cov['trendline'].update(raw_geometry_count=1,independent_geometry_anchor_count=1)
        got=audit(period='H4',entry=100.,direction='long',atr=2.,raw=raw,coverage=cov,selected=selected,stop=98.)
        self.assertFalse(got['raw_geometry_complete'])
        self.assertFalse(got['eligible_context_geometry_complete'])
        self.assertFalse(got['local_corridor_closed'])
        self.assertIsNone(got['conditional_local_raw_space_upper_distance'])
        self.assertIsNone(got['conditional_local_raw_space_to_model_risk_upper'])
        self.assertIsNone(got['reference_RR'])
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
    def test_resealed_split_graph_cannot_close_conditional_corridor(self):
        from src.research_simplified.hybrid_math import digest
        for direction,selected,near in (
            ('long',r('horizontal','a',103.,103.2),r('gap','near',104.,104.1)),
            ('short',r('horizontal','a',96.8,97.),r('gap','near',95.9,96.))):
            raw=[selected,near]
            # This is a genuine narrower-ATR graph, but not the graph for
            # the declared ATR=2. Resealing alone must not make it valid.
            g=make_graph('H4',.5,raw,True)
            g['owner_raw_geometry_sha256']=digest(['H4',2.,raw])
            args=dict(period='H4',entry=100.,direction=direction,atr=2.,raw=raw,coverage=coverage(raw),selected=selected)
            good=audit(**args)
            self.assertFalse(good['local_corridor_closed'])
            bad=audit(**args,graph=g)
            self.assertEqual(bad['reason'],'LOCAL_D02_GRAPH_INDEX_OR_COMPONENT_BINDING_UNKNOWN')
            self.assertFalse(bad['local_corridor_closed'])
            self.assertIsNone(bad['conditional_local_raw_space_to_model_risk_upper'])

    def test_resealed_overwidth_metadata_cannot_grant_closure(self):
        from src.production.structure.fusion_audit import _hash
        selected=r('horizontal','wide',103.,106.)
        raw=[selected];g=make_graph('D1',2.,raw,True)
        g['overwidth_keys']=()
        for node in g['nodes'].values():node['overwidth_members']=()
        g['decision_graph_sha256']=_hash({'nodes':g['nodes'],'adjacency':g['adjacency']})
        out=audit(period='D1',entry=100.,direction='long',atr=2.,raw=raw,coverage=coverage(raw),selected=selected,graph=g,stop=98.)
        self.assertEqual(out['reason'],'LOCAL_D02_GRAPH_INDEX_OR_COMPONENT_BINDING_UNKNOWN')
        self.assertFalse(out['local_corridor_closed'])
        self.assertIsNone(out['conditional_local_raw_space_upper_distance'])
        self.assertIsNone(out['reference_RR'])
    def test_exact_geometry_reuses_connectivity_across_entry_paths(self):
        from src.research_simplified.hybrid_obstacle_corridor import _necessary_connectivity
        selected=r('horizontal','a',103.,103.2);raw=[selected,r('gap','wide',104.,107.)]
        graph=make_graph('D1',2.,raw,True)
        _necessary_connectivity.cache_clear()
        for entry in (100.,100.5,101.):
            out=audit(period='D1',entry=entry,direction='long',atr=2.,raw=raw,coverage=coverage(raw),selected=selected,graph=graph)
            self.assertEqual(out['reason'],'POSSIBLE_NEARER_TIE_OR_FUSION_COMPONENT_INFLUENCE_RETAINS_UNKNOWN')
            self.assertFalse(out['local_corridor_closed'])
        self.assertEqual(_necessary_connectivity.cache_info().misses,1)
        self.assertEqual(_necessary_connectivity.cache_info().hits,2)
if __name__=='__main__':unittest.main()
