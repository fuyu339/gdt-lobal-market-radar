"""Exercise actual frozen PA/G kernels with genuine existing synthetic inputs.

All data are engineering fixtures. A mathematical pass/negative never
becomes an actual formal qualification or trade authority.
"""
import unittest
from dataclasses import replace
from copy import deepcopy
from tests import test_production_pa_adapter as pa
from tests import test_production_g_adapter as g
from src.production.integration.g_adapter import run_g_adapter,decision_plan_from_g_event
from src.production.integration.formal_rr_join import classify_bound_plan


class FormalPathRRJoin(unittest.TestCase):
    def assert_synthetic(self,receipt,classification,rr=None):
        self.assertEqual(receipt['synthetic_classification'],classification)
        self.assertEqual(receipt['classification'],'UNKNOWN')
        self.assertIsNone(receipt['formal_rr_pass']);self.assertIsNone(receipt['formal_net_RR'])
        self.assertIsNone(receipt['formal_trade_eligible']);self.assertIsNone(receipt['actual_fill'])
        self.assertIsNone(receipt['actual_known_at']);self.assertEqual(receipt['M5'],'LOCKED')
        if rr is not None:
            self.assertAlmostEqual(receipt['synthetic_net_RR'],rr)
            self.assertTrue(receipt['arithmetic_verified'])
            self.assertEqual(len(receipt['execution_binding_sha256']),64)
        else:self.assertIsNone(receipt['synthetic_net_RR'])

    def test_g_full_obstacle_verified_positive_negative_missing(self):
        req=g.make();good=run_g_adapter(req)
        self.assertTrue(good.eligible)
        self.assert_synthetic(good.evidence['formal_path_rr_evidence'],'QUALIFIED',1.9605894448252328)
        lower=replace(req.obstacles.obstacles[0],lower=106.,upper=106.4)
        bad=run_g_adapter(replace(req,obstacles=replace(req.obstacles,obstacles=(lower,))))
        self.assertFalse(bad.eligible)
        self.assert_synthetic(bad.evidence['formal_path_rr_evidence'],'PROVED_NEGATIVE',.8639479095270781)
        missing=run_g_adapter(replace(req,obstacles=replace(req.obstacles,complete=False)))
        self.assertEqual(missing.status,'BLOCKED')
        self.assert_synthetic(missing.evidence['formal_path_rr_evidence'],'UNKNOWN')
        cost=run_g_adapter(replace(req,quote=replace(req.quote,quote=replace(req.quote.quote,cost_basis=None))))
        self.assertEqual(cost.status,'BLOCKED');self.assert_synthetic(cost.evidence['formal_path_rr_evidence'],'UNKNOWN')
        # No arithmetic proof may be treated as actual source authority.
        plan=decision_plan_from_g_event(good.events['G1'],evidence=good.evidence)
        q=classify_bound_plan(plan,synthetic=False,obstacle_complete=True,protection_verified=True,
            entry_reference_verified=True,cost_review_status='SYNTHETIC_VERIFIED',source_clock_verified=True,clock_times={})
        self.assertEqual(q['classification'],'UNKNOWN');self.assertIsNone(q['formal_net_RR'])
        # Changed first obstacle geometry even with the original rr cannot
        # acquire either synthetic or actual math qualification.
        forged=deepcopy(plan);forged['execution_binding']['first_obstacle']['lower']-=.5
        q=classify_bound_plan(forged,synthetic=True,obstacle_complete=True,protection_verified=True,
            entry_reference_verified=True,cost_review_status='SYNTHETIC_VERIFIED')
        self.assert_synthetic(q,'UNKNOWN')
        print('G_FORMAL_PATH_RR_SYNTHETIC',good.evidence['formal_path_rr_evidence']['synthetic_net_RR'],
              bad.evidence['formal_path_rr_evidence']['synthetic_net_RR'],'MISSING_COST_AND_OBSTACLE_UNKNOWN')

    def test_pa_exact_path_independent_and_verified_negative(self):
        f,a,h,c,i,t=pa.setup();good=pa.run((f,a,h,c,i,t))
        self.assert_synthetic(good['formal_path_rr_evidence']['E1'],'QUALIFIED',2.280254777070064)
        self.assertEqual(good['result']['eligible'],'TRUE')
        # E1 is proved low RR, sibling E2 still lacks first quote.
        c=replace(c,quote=replace(c.quote,buy=103.45,sell=103.43))
        bad=pa.run((f,a,h,c,i,t))
        self.assert_synthetic(bad['formal_path_rr_evidence']['E1'],'PROVED_NEGATIVE',.12691466083150868)
        self.assert_synthetic(bad['formal_path_rr_evidence']['E2'],'UNKNOWN')
        self.assertEqual(bad['result']['eligible'],'UNKNOWN')
        missing=pa.run((f,a,h,replace(c,cost_basis=None),i,t))
        self.assertEqual(missing['status'],'NOT_RUN')
        self.assert_synthetic(missing['formal_path_rr_evidence']['E1'],'UNKNOWN')
        print('PA_FORMAL_PATH_RR_SYNTHETIC',good['formal_path_rr_evidence']['E1']['synthetic_net_RR'],
              bad['formal_path_rr_evidence']['E1']['synthetic_net_RR'],'SIBLING_AND_MISSING_COST_UNKNOWN')
