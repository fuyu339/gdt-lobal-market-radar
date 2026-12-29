import unittest
from copy import deepcopy
from src.research_simplified.hybrid_conditional_plan import build,known_local_obstacle,checked_local_obstacle
from test_hybrid_conditional_plan import fixture
class PlanObstacleBinding(unittest.TestCase):
    def row(self,direction='long'):
        return known_local_obstacle(rows=[dict(identity='z',geometry=True,anchor=True,role_verified=True,
                  role='resistance'if direction=='long'else'support',method='horizontal',stars=3,
                  lower=103. if direction=='long'else 96.,upper=104. if direction=='long'else 97.)],
                  direction=direction,entry=100.,atr=2.)
    def test_current_close_mirror_and_no_target(self):
        for direction in ('long','short'):
            q=self.row(direction);self.assertEqual(checked_local_obstacle(q,direction=direction,entry=100.),q)
            self.assertIsNone(checked_local_obstacle(q,direction=direction,entry=101.))
            other='short'if direction=='long'else'long'
            self.assertIsNone(checked_local_obstacle(q,direction=other,entry=100.))
    def test_nested_scope_and_conflicting_copy_not_promoted(self):
        q=self.row();d=fixture();d['reference_current_close']=100.
        d['conditional_reference']={'nearest_known_local_obstacle':q,'scope':'PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY',
           'score_authority':False,'reference_current_close':100.}
        p=build(d);self.assertEqual(p['known_local_obstacle'],q);self.assertIsNone(p['effective_target']);self.assertIsNone(p['reference_RR'])
        d['conditional_reference']['reference_current_close']=101.;self.assertIsNone(build(d)['known_local_obstacle'])
        d['conditional_reference']['reference_current_close']=100.;d['nearest_known_local_obstacle']={**q,'distance':4.}
        self.assertIsNone(build(d)['known_local_obstacle'])
    def test_extraneous_fields_and_false_no_edge_rejected(self):
        q=self.row();self.assertIsNone(checked_local_obstacle({**q,'formal_target':103.},direction='long',entry=100.))
        q={**q,'status':'NO_KNOWN_LOCAL_VALID_RAW_OBSTACLE_WITHIN_4ATR'}
        self.assertIsNone(checked_local_obstacle(q,direction='long',entry=100.))
