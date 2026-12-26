from dataclasses import replace
import unittest
from src.research_simplified.hybrid_obstacle_scope import RawPeriodScope,period_binding,merge
from src.research_simplified.hybrid_math import digest,_stamp
from src.production.structure.calculation import METHODS

class ObstacleScopeTest(unittest.TestCase):
    def setup(self):
        self.at='2024-01-03T00:00:00+00:00'
        self.pins={p:p+'-fixed-hash'for p in ('D1','H4','W1','MN')}
        body={'scope':'PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY','score_authority':False,'reference_current_close':100.,'nominal_risk_distance':2.,'nominal_protection_valid':True,'local_raw_obstacle_edge':103.}
        scope=('c','s','SYNTHETIC','fixed',_stamp(self.at),'long','D1',self.pins['D1'])
        self.ref={'scope':scope,'reference':body,'binding_sha':digest([scope,body])}
    def scope(self,p,raw=(),**kwargs):
        q=RawPeriodScope('c','s','SYNTHETIC','fixed',p,self.at,'2024-01-02T00:00:00+00:00','2024-01-02T01:00:00+00:00',self.pins[p],2.,raw,tuple((m,sum(r[0]==m for r in raw))for m in METHODS),True,True,'')
        q=replace(q,**kwargs)
        return replace(q,binding_sha=period_binding(q))
    def run_merge(self,*q):
        return merge(candidate_id='c',snapshot_id='s',instrument='SYNTHETIC',source='fixed',evaluation_at=self.at,direction='long',execution_period='D1',reference=self.ref,owner_frame_pins=self.pins,period_scopes=q)
    def test_missing_higher_does_not_grant_target(self):
        self.setup();x=self.run_merge(self.scope('D1',(('horizontal','a',103.,104.),)))
        self.assertEqual(x['local_raw_edge_to_nominal_risk'],1.5)
        self.assertEqual(x['period_diagnostics']['D1']['necessary_possible_distance_lower_bound'],3.)
        self.assertIsNone(x['potential_cross_period_impact']);self.assertEqual(set(x['missing_periods']),{'H4','W1','MN'});self.assertIsNone(x['target']);self.assertFalse(x['score_authority'])
    def test_cross_period_nearer_geometry_but_no_role(self):
        self.setup();x=self.run_merge(self.scope('D1',(('horizontal','a',103.,104.),)),self.scope('W1',(('density','w',101.,102.),)),self.scope('MN'),self.scope('H4'))
        self.assertTrue(x['cross_period_geometry_complete']);self.assertTrue(x['potential_cross_period_impact']);self.assertEqual(x['period_diagnostics']['W1']['necessary_possible_distance_lower_bound'],1.)
        self.assertIsNone(x['reference_RR']);self.assertIsNone(x['net_RR'])
    def test_wrong_clock_hash_duplicate_and_incomplete(self):
        self.setup();d=self.scope('D1')
        for q in (replace(d,binding_sha='wrong'),self.scope('D1',source='other'),self.scope('D1',source_available_at='2024-01-04T00:00:00+00:00')):
            with self.assertRaises(ValueError):self.run_merge(q)
        with self.assertRaises(ValueError):self.run_merge(d,d)
        self.assertIn('D1',self.run_merge(self.scope('D1',frame_complete=False))['missing_periods'])
        self.ref['reference']['reference_current_close']=101.
        with self.assertRaises(ValueError):self.run_merge(d)
if __name__=='__main__':unittest.main()
