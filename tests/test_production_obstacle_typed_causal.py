"""Actual deterministic synthetic PA/G obstacle checks, never market evidence."""
from copy import deepcopy
from dataclasses import replace
from unittest import TestCase

import pandas as pd
from src.production.decisions.score import audit_execution_binding
from src.production.integration.formal_rr_join import classify_bound_plan
from src.production.integration.pa_adapter import evaluate_pa_adapter,historical_prefix_digests
from test_production_obstacle_search_binding import plans,short_plans
from test_production_pa_adapter import setup,run,EntryEvidence


def evaluate_near_rating(stars,direction):
    f,a,h,c,i,t=setup()
    near=replace(h.obstacles[0],obstacle_id="near",lower=100.7,upper=100.8,stars=stars)
    h=replace(h,obstacles=(near,*h.obstacles))
    if direction=="long":
        return run((f,a,h,c,i,t))
    for bars in f.values():
        old=bars.copy()
        bars[["open","high","low","close"]]=200-old[["open","low","high","close"]].to_numpy()
    def zone(z):
        return replace(z,zone_lower=200-z.zone_upper,zone_upper=200-z.zone_lower,kind="resistance")
    dirs={k:"down" for k in c.market_directions}
    h=replace(h,zone=zone(h.zone),parent_zone=zone(h.parent_zone),
              obstacles=tuple(replace(o,lower=200-o.upper,upper=200-o.lower,kind="support") for o in h.obstacles),
              signal_market_directions=dirs,
              prior_prefix_digests=historical_prefix_digests(f,h.prior_as_of),
              signal_prefix_digests=historical_prefix_digests(f,h.signal_as_of))
    c=replace(c,quote=replace(c.quote,buy=99.57,sell=99.55),
              path_references={"E1":EntryEvidence(99.55,t,"synthetic_source",True,True)},
              market_directions=dirs,cost_basis=replace(c.cost_basis,direction="short",entry_side="bid",exit_side="ask"))
    return evaluate_pa_adapter(f,a,"synthetic_snapshot",i,"short",c,h,as_of=t,synthetic_fixture=True)


class TypedCausalObstacles(TestCase):
    def test_malformed_near_horizontal_rating_cannot_grant_far_target(self):
        for direction in ("long","short"):
            for stars in (-1.,False,"2.5",None,float("nan")):
                with self.subTest(direction=direction,stars=stars):
                    r=evaluate_near_rating(stars,direction)
                    path=next(x for x in r["result"]["paths"] if x["path_id"]=="E1")
                    self.assertEqual(path["status"],"UNKNOWN")
                    self.assertIsNone(path["target"])
                    self.assertFalse(any(p["path_id"]=="E1" and p["status"]=="ELIGIBLE" for p in r["plans"]))
            r=evaluate_near_rating(2.5,direction)
            p=next(x for x in r["plans"] if x["path_id"]=="E1")
            self.assertEqual(p["first_obstacle_id"],"target")
            self.assertEqual(p["formal_path_rr_evidence"]["synthetic_classification"],"QUALIFIED")
            self.assertEqual(p["formal_path_rr_evidence"]["classification"],"UNKNOWN")
            r=evaluate_near_rating(3,direction)
            p=next(x for x in r["plans"] if x["path_id"]=="E1")
            self.assertEqual(p["first_obstacle_id"],"near")
            self.assertEqual(p["formal_path_rr_evidence"]["synthetic_classification"],"PROVED_NEGATIVE")
            self.assertEqual(p["formal_path_rr_evidence"]["classification"],"UNKNOWN")

    def test_obstacle_causal_transport_cannot_change_proof_domain(self):
        for p in (*plans(),*short_plans()):
            with self.subTest(path=p["path_id"],direction=p["direction"]):
                self.assertIs(audit_execution_binding(p,require_actual_source=False)[0],True)
                q=deepcopy(p);z=q["execution_binding"]["first_obstacle"]
                if p["method"]=="G":
                    z.pop("available_idx")
                    expected=(None,"INDEPENDENT_FIRST_OBSTACLE_AVAILABILITY_UNVERIFIED")
                else:
                    z["available_idx"]=1;z["signal_idx"]=2
                    z["confirmed_at"]=(pd.Timestamp(p["signal_time"])+pd.Timedelta(days=1)).isoformat()
                    expected=(False,"INDEPENDENT_FIRST_OBSTACLE_AFTER_SIGNAL")
                self.assertEqual(audit_execution_binding(q,require_actual_source=False),expected)
                out=classify_bound_plan(q,synthetic=True,obstacle_complete=True,protection_verified=True,
                    entry_reference_verified=True,cost_review_status="SYNTHETIC_VERIFIED")
                self.assertEqual(out["synthetic_classification"],"UNKNOWN")
                self.assertIsNone(out["synthetic_net_RR"])
                self.assertIsNone(out["formal_trade_eligible"])
                if p["method"]=="PA":
                    z.pop("confirmed_at")
                    self.assertEqual(audit_execution_binding(q,require_actual_source=False),
                        (None,"INDEPENDENT_FIRST_OBSTACLE_AVAILABILITY_UNVERIFIED"))

    def test_horizontal_rating_transport_requires_typed_numeric_evidence(self):
        for p in (*plans(),*short_plans()):
            for bad in (False,"4.0",-1.):
                with self.subTest(path=p["path_id"],direction=p["direction"],bad=bad):
                    q=deepcopy(p);q["execution_binding"]["first_obstacle"]["stars"]=bad
                    self.assertEqual(audit_execution_binding(q,require_actual_source=False),
                        (False,"INDEPENDENT_FIRST_OBSTACLE_HORIZONTAL_STARS_INVALID"))

    def test_direct_g_kernel_handles_untyped_horizontal_without_exception_or_exclusion(self):
        from tests.test_production_obstacle_completeness import G,ObstacleCompleteness
        fixture=ObstacleCompleteness()
        near=replace(G,obstacle_id="near",lower=101.,upper=101.5)
        for bad in (-1.,False,"2.5",None,float("nan")):
            with self.subTest(bad=bad):
                self.assertEqual(fixture.g([G,replace(near,stars=bad)]),
                    (None,None,None,"NEARER_OBSTACLE_UNVERIFIED"))
        self.assertEqual(fixture.g([G,replace(near,stars=2.5)])[1:3],("far",True))
        self.assertEqual(fixture.g([G,replace(near,stars=3.)])[1:3],("near",True))
