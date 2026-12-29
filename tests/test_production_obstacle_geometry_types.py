"""Malformed geometry cannot be considered a complete causal obstacle universe."""
from dataclasses import replace
from copy import deepcopy
import unittest
import numpy as np
from tests import test_production_g_adapter as g
from tests import test_production_pa_adapter as pa
from tests import test_production_obstacle_completeness as k
from tests import test_production_obstacle_search_binding as source_plans
from src.production.integration.g_adapter import run_g_adapter,decision_plan_from_g_event
from src.production.decisions.score import audit_execution_binding
from src.production.integration.formal_rr_join import classify_bound_plan


class ExactObstacleGeometryTypes(unittest.TestCase):
    def test_malformed_far_member_cannot_be_silently_excluded_by_adapters(self):
        # numpy bool is not an admitted numeric price, even if float(v)==1.
        # A whole-universe archive cannot treat that as an observed price
        # behind the current anchor and silently authorize the farther target.
        req=g.make();bad=replace(req.obstacles.obstacles[0],obstacle_id='malformed',lower=np.bool_(True),upper=np.bool_(True))
        r=run_g_adapter(replace(req,obstacles=replace(req.obstacles,obstacles=(bad,*req.obstacles.obstacles))))
        self.assertEqual(r.status,'BLOCKED')
        self.assertEqual(r.evidence['formal_path_rr_evidence']['synthetic_classification'],'UNKNOWN')
    def test_malformed_far_member_cannot_be_silently_excluded_by_pa(self):
        f,a,h,c,i,t=pa.setup()
        bad=replace(h.obstacles[0],obstacle_id='malformed',lower=np.bool_(True),upper=np.bool_(True))
        r=pa.run((f,a,replace(h,obstacles=(bad,*h.obstacles)),c,i,t))
        self.assertEqual(r['status'],'NOT_RUN')
        self.assertFalse(r['plans'])

    def test_standalone_kernels_fail_closed_on_malformed_geometry(self):
        fixture=k.ObstacleCompleteness()
        for lower,upper in ((True,True),(np.bool_(True),np.bool_(True)),('1','2'),(float('nan'),2.)):
            with self.subTest(lower=lower,upper=upper):
                p=replace(k.P,obstacle_id='malformed',lower=lower,upper=upper)
                g_row=replace(k.G,obstacle_id='malformed',lower=lower,upper=upper)
                self.assertEqual(fixture.pa([p,k.P]),(None,'UNKNOWN'))
                self.assertIsNone(fixture.g([g_row,k.G])[2])

    def test_malformed_obstacle_identity_invalidates_universe_without_exception(self):
        fixture=k.ObstacleCompleteness()
        for oid in ("", "  ", 9, ["not-a-stable-id"]):
            with self.subTest(oid=oid):
                p=replace(k.P,obstacle_id=oid,lower=90.,upper=91.)
                g_row=replace(k.G,obstacle_id=oid,lower=90.,upper=91.)
                self.assertEqual(fixture.pa([p,k.P]),(None,'UNKNOWN'))
                self.assertIsNone(fixture.g([g_row,k.G])[2])
                req=g.make()
                out=run_g_adapter(replace(req,obstacles=replace(req.obstacles,obstacles=(g_row,*req.obstacles.obstacles))))
                self.assertEqual(out.status,"BLOCKED")
                f,a,h,c,i,t=pa.setup()
                pa_row=replace(h.obstacles[0],obstacle_id=oid,lower=90.,upper=91.)
                out=pa.run((f,a,replace(h,obstacles=(pa_row,*h.obstacles)),c,i,t))
                self.assertEqual(out["status"],"NOT_RUN")

    def test_geometry_transport_does_not_coerce_json_numeric_strings(self):
        for p in (*source_plans.plans(),*source_plans.short_plans()):
            self.assertIs(audit_execution_binding(p,require_actual_source=False)[0],True)
            for key in ('lower','upper'):
                q=deepcopy(p);geom=q['execution_binding']['first_obstacle'];geom[key]=str(geom[key])
                with self.subTest(method=p['method'],direction=p['direction'],key=key):
                    self.assertIsNot(audit_execution_binding(q,require_actual_source=False)[0],True)
                    joined=classify_bound_plan(q,synthetic=True,obstacle_complete=True,
                        protection_verified=True,entry_reference_verified=True,cost_review_status='SYNTHETIC_VERIFIED')
                    self.assertEqual(joined['synthetic_classification'],'UNKNOWN')
