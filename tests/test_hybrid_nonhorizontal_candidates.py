"""New structural proof binding unit controls, no market data or signal fabrication."""
import unittest
from dataclasses import replace
from datetime import timezone
import pandas as pd
from src.research_simplified.hybrid_nonhorizontal_candidates import match_pair,project,role_key
from src.research_simplified.hybrid_nonhorizontal_roles import ConditionalRole
from src.research_simplified.hybrid_g3456_kernel import Scope,PrefixCache
from src.research_simplified.hybrid_current_kernel import _frame_digest

class TestNonhorizontal(unittest.TestCase):
    def fixture(self):
        t=pd.date_range('2024-01-01',periods=24,freq='4h',tz='UTC')
        f=pd.DataFrame([[100.,101.,99.,100.,True]]*24,index=t,columns=['open','high','low','close','is_closed'])
        _,h=_frame_digest(f);s=Scope('SYNTHETIC_PROOF_UNIT','SYNTHETIC_FIXTURE','H4','2024-01-06T00:00:00+00:00',h)
        cache=PrefixCache(f,s)
        model=tuple(sorted({'base_idx':0,'base_price':98.,'slope':.05,'offset':0.,'recognition_idx':10,'recognition_at':t[10].isoformat(),'recognition_sha256':'a'*64,'source_timeframe':'H4'}.items()))
        def mk(j):
            _,p=_frame_digest(f.iloc[:j+1]);v=98.+.05*j
            return ConditionalRole('trendline','support','id','1',tuple(t[k].isoformat() for k in (0,4,8)),'SOURCE_LABEL',
                    'H4',s.source_id,s.instrument_id,p,h,t[j].isoformat(),t[10].isoformat(),s.captured_at,
                    (v,v),'proof'+str(j),('r1',),model)
        return cache,mk(22),mk(23)

    def test_unchanged_projection_identity_and_capture(self):
        cache,a,b=self.fixture()
        self.assertEqual(match_pair(a,b,cache,22,23,'long'),role_key(a))
        self.assertNotEqual(a.bounds,b.bounds)
        self.assertEqual(project(a,23),b.bounds)
        self.assertIsNone(match_pair(a,replace(b,captured_at='2024-01-07T00:00:00+00:00'),cache,22,23,'long'))
        self.assertIsNone(match_pair(a,replace(b,zone_version='2'),cache,22,23,'long'))
        self.assertIsNone(match_pair(a,replace(b,source_frame_sha256='b'*64),cache,22,23,'long'))

    def test_shared_current_entry_no_pattern_no_role_candidate(self):
        from src.research_simplified.hybrid_current_kernel import run_synthetic
        t=pd.date_range('2024-02-01',periods=250,freq='4h',tz='UTC')
        f=pd.DataFrame([[10.,10.2,9.8,10.05,True]]*250,index=t,columns=['open','high','low','close','is_closed'])
        r=run_synthetic(f,fixture_id='SYNTHETIC_NONH_PA_ABSENT',captured_at='2024-04-01T00:00:00+00:00',period='H4')
        self.assertEqual(r['source_scope'],'H4_HORIZONTAL_AND_CONDITIONAL_NONH_PA')
        self.assertEqual(r['strategy_results']['PA']['count'],0)
        self.assertEqual(r['approach_counts']['NONHORIZONTAL_PA_NO_LATEST_STANDARD_SHAPE'],1)
        self.assertEqual(r['strategy_results']['G1'],'NOT_RUN_REQUIRES_D1_ORIGIN')
    def test_impulse_exact_two_reactions_static_only(self):
        cache,a,b=self.fixture()
        a=replace(a,method='impulse_origin',projection_model=None,bounds=(98.,99.),reaction_ids=('r1','r2'),anchor_label_clock='DERIVED_NOMINAL_END')
        b=replace(b,method='impulse_origin',projection_model=None,bounds=(98.,99.),reaction_ids=('r1','r2'),anchor_label_clock='DERIVED_NOMINAL_END')
        self.assertIsNotNone(match_pair(a,b,cache,22,23,'long'))
        self.assertIsNone(match_pair(a,replace(b,reaction_ids=('r1','r1')),cache,22,23,'long'))
        self.assertIsNone(match_pair(a,replace(b,bounds=(98.,99.1)),cache,22,23,'long'))
        self.assertIsNone(match_pair(a,replace(b,method='fibonacci'),cache,22,23,'long'))
if __name__=='__main__':unittest.main()
