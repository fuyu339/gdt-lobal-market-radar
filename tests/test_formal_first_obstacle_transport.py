"""Full typed synthetic archive must prevent downstream farther-target reseal."""
from copy import deepcopy
from dataclasses import replace
from unittest import TestCase
from tests.test_g_verified_live_quote_path_1415 import case
from tests.test_g_typed_archive_lifecycle_binding import typed
from tests import test_pa_typed_execution_clock as pa
from src.production.integration.g_adapter import run_g_adapter,decision_plan_from_g_event
from src.production.integration.formal_rr_join import classify_bound_plan,verify_join_for_plan

class FormalFirstObstacleTransport(TestCase):
    def reselect_far(self,p,far):
        q=deepcopy(p);row=q['execution_binding'];z=row['first_obstacle']
        z.update(obstacle_id=far.obstacle_id,lower=far.lower,upper=far.upper,stars=far.stars)
        if 'available_idx' in z:z['available_idx']=far.available_idx
        else:z.update(created_at=far.created_at,confirmed_at=far.confirmed_at)
        q['first_obstacle_id']=far.obstacle_id;target=far.lower-z['target_buffer'];reward=target-q['entry'];risk=q['entry']-q['stop']
        for x in (q,row):x.update(target=target,rr_current=reward/risk,rr_net=(reward-row['cost_win'])/(risk+row['cost_loss']))
        self.assertGreaterEqual(q['rr_net'],1.5)
        q['formal_path_rr_evidence']=classify_bound_plan(q,synthetic=True,obstacle_complete=True,protection_verified=True,entry_reference_verified=True,cost_review_status='SYNTHETIC_VERIFIED')
        return q
    def test_g_complete_near_archive_rejects_farther_reseal(self):
        req,_=case('G1');far=req.obstacles.obstacles[0];near=replace(far,obstacle_id='near',lower=106.,upper=106.4)
        req=replace(req,obstacles=replace(req.obstacles,obstacles=(near,far)));r=req.quote.quote.reference_price;req,_=typed(req,[(r-.02,r),(r-.02,r)])
        out=run_g_adapter(req);self.assertEqual(out.status,'COMPLETE',out.reject_reasons)
        p=decision_plan_from_g_event(out.events['G1'],evidence=out.evidence)
        self.assertEqual(p['first_obstacle_id'],'near');self.assertEqual(verify_join_for_plan(p,allow_synthetic=True)['gate'],False)
        q=self.reselect_far(p,far);print('SYNTHETIC_G_ORIGINAL_NEAR_NET',p['rr_net'],'SUBSTITUTED_FAR_NET',q['rr_net'])
        self.assertEqual(q['formal_path_rr_evidence']['synthetic_classification'],'UNKNOWN');self.assertIsNone(verify_join_for_plan(q,allow_synthetic=True)['gate'])
    def test_pa_complete_near_archive_rejects_farther_reseal(self):
        c=pa.PATypedExecutionClock();f,a,h,ctx,i,cut,arch,cost=c.fixture(100.45);far=h.obstacles[0];near=replace(far,obstacle_id='near',lower=102.1,upper=102.3)
        h=replace(h,obstacles=(near,far));out=c.run_typed((f,a,h,ctx,i,cut,arch,cost));p=next(x for x in out['observed_plans'] if x['path_id']=='E1')
        self.assertEqual(p['first_obstacle_id'],'near');self.assertEqual(verify_join_for_plan(p,allow_synthetic=True)['gate'],False)
        q=self.reselect_far(p,far);print('SYNTHETIC_PA_ORIGINAL_NEAR_NET',p['rr_net'],'SUBSTITUTED_FAR_NET',q['rr_net'])
        self.assertEqual(q['formal_path_rr_evidence']['synthetic_classification'],'UNKNOWN');self.assertIsNone(verify_join_for_plan(q,allow_synthetic=True)['gate'])
