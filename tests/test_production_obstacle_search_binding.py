"""Frozen obstacle search origin must survive actual in-process adapter transport.

Only isolated synthetic fixtures, not a source signer, market opportunity or
formal actual-source acceptance. No score or target-selection rule changes.
"""
from copy import deepcopy
from dataclasses import replace
from unittest import TestCase
from src.production.decisions.score import audit_execution_binding
from src.production.integration.g_adapter import run_g_adapter,decision_plan_from_g_event,prefix_digest
from src.production.integration.formal_rr_join import classify_bound_plan
from test_production_g_adapter import make
from test_production_pa_adapter import setup,run,EntryEvidence
from src.production.integration.pa_adapter import evaluate_pa_adapter,historical_prefix_digests


def plans():
    req=make();g=run_g_adapter(req)
    gp=decision_plan_from_g_event(g.events["G1"],evidence=g.evidence)
    f,a,h,c,i,t=setup()
    e1=next(x for x in run((f,a,h,c,i,t))["plans"] if x["path_id"]=="E1")
    c2=replace(c,quote=replace(c.quote,buy=100.61,sell=100.59),
               path_references={"E2":EntryEvidence(100.61,t,"synthetic_source",True,True)})
    e2=next(x for x in run((f,a,h,c2,i,t))["plans"] if x["path_id"]=="E2")
    return gp,e1,e2


def short_plans():
    req=make();old=req.frame.bars;b=old.copy()
    b[["open","high","low","close"]]=200-old[["open","low","high","close"]].to_numpy()
    z=req.zone.zone
    za=replace(req.zone,zone=replace(z,lower=200-z.upper,upper=200-z.lower,role="resistance"),
               prefix_sha256=prefix_digest(b,z.frozen_idx))
    o=req.obstacles.obstacles[0]
    oa=replace(req.obstacles,obstacles=(replace(o,lower=200-o.upper,upper=200-o.lower,role="support"),),
               prefix_sha256=prefix_digest(b,req.obstacles.signal_index))
    q=req.quote.quote
    qa=replace(req.quote,side="bid",quote=replace(q,reference_price=200-q.reference_price,
               current_price=200-q.current_price,cost_basis=replace(q.cost_basis,direction="short",entry_side="bid",exit_side="ask")))
    out=run_g_adapter(replace(req,frame=replace(req.frame,bars=b),zone=za,obstacles=oa,quote=qa,
                             environment={k:"down" for k in req.environment},path="G2"))
    gp=decision_plan_from_g_event(out.events["G2"],evidence=out.evidence)
    f,a,h,c,i,t=setup()
    for bars in f.values():
        old=bars.copy()
        bars[["open","high","low","close"]]=200-old[["open","low","high","close"]].to_numpy()
    def mz(z):return replace(z,zone_lower=200-z.zone_upper,zone_upper=200-z.zone_lower,kind="resistance")
    directions={k:"down" for k in c.market_directions}
    o=h.obstacles[0]
    h=replace(h,zone=mz(h.zone),parent_zone=mz(h.parent_zone),
              obstacles=(replace(o,lower=200-o.upper,upper=200-o.lower,kind="support"),),signal_market_directions=directions,
              prior_prefix_digests=historical_prefix_digests(f,h.prior_as_of),
              signal_prefix_digests=historical_prefix_digests(f,h.signal_as_of))
    result=[]
    for path,price in (("E1",99.55),("E2",99.39)):
        ctx=replace(c,quote=replace(c.quote,buy=price+.02,sell=price),
                    path_references={path:EntryEvidence(price,t,"synthetic_source",True,True)},
                    market_directions=directions,cost_basis=replace(c.cost_basis,direction="short",entry_side="bid",exit_side="ask"))
        out=evaluate_pa_adapter(f,a,"synthetic_snapshot",i,"short",ctx,h,as_of=t,synthetic_fixture=True)
        result.append(next(p for p in out["plans"] if p["path_id"]==path))
    return gp,*result


def shift_target_beyond_scope(p):
    """Deliberately rebind consistent arithmetic but illegally move edge."""
    q=deepcopy(p);row=q["execution_binding"];z=row["first_obstacle"]
    sign=1 if q["direction"]=="long" else -1
    edge=z["search_origin"]+sign*(4*z["atr20_before_signal"]+1.)
    z["lower"]=edge if sign==1 else edge-.1
    z["upper"]=edge+.1 if sign==1 else edge
    target=edge-sign*z["target_buffer"]
    risk=sign*(q["entry"]-q["stop"]);reward=sign*(target-q["entry"])
    for x in (row,q):
        x.update(target=target,rr_current=reward/risk,
                 rr_net=(reward-row["cost_win"])/(risk+row["cost_loss"]))
    return q


class ObstacleSearchBinding(TestCase):
    def test_canonical_g_and_two_pa_origins_match_source_not_current_quote(self):
        for p in (*plans(),*short_plans()):
            with self.subTest(path=p["path_id"],direction=p["direction"]):
                row=p["execution_binding"];z=row["first_obstacle"]
                expected="FROZEN_SIGNAL_CLOSE" if p["path_id"] in ("G1","G2","E1") else "FROZEN_PLANNED_ENTRY"
                self.assertEqual(z["search_origin_kind"],expected)
                self.assertEqual(z["search_origin"],p["adapter_source_binding"]["obstacle_search_origin"])
                self.assertNotEqual(z["search_origin"],row["current_quote"])
                if expected=="FROZEN_PLANNED_ENTRY":
                    self.assertEqual(z["search_origin"],p["planned_entry"])
                self.assertIs(audit_execution_binding(p,require_actual_source=False)[0],True)
                self.assertEqual(p["formal_path_rr_evidence"]["synthetic_classification"],"QUALIFIED")
                self.assertEqual(p["formal_path_rr_evidence"]["classification"],"UNKNOWN")

    def test_outside_4atr_cannot_pass_even_with_recomputed_price_arithmetic(self):
        for p in (*plans(),*short_plans()):
            with self.subTest(path=p["path_id"],direction=p["direction"]):
                q=shift_target_beyond_scope(p)
                self.assertEqual(audit_execution_binding(q,require_actual_source=False),
                    (False,"INDEPENDENT_FROZEN_OBSTACLE_OUTSIDE_4ATR"))
                r=classify_bound_plan(q,synthetic=True,obstacle_complete=True,protection_verified=True,
                        entry_reference_verified=True,cost_review_status="SYNTHETIC_VERIFIED")
                self.assertEqual(r["synthetic_classification"],"UNKNOWN")
                self.assertIsNone(r["synthetic_net_RR"])
                self.assertIsNone(r["formal_trade_eligible"])

    def test_missing_wrong_origin_and_rebound_pa_path_do_not_gain_authority(self):
        gp,e1,e2=plans()
        for p in (gp,e1,e2):
            with self.subTest(path=p["path_id"]):
                q=deepcopy(p);q["execution_binding"]["first_obstacle"].pop("search_origin")
                self.assertEqual(audit_execution_binding(q,require_actual_source=False),
                    (None,"INDEPENDENT_FROZEN_OBSTACLE_SEARCH_ORIGIN_UNVERIFIED"))
                q=deepcopy(p);q["execution_binding"]["first_obstacle"]["search_origin"]+=.1
                self.assertEqual(audit_execution_binding(q,require_actual_source=False),
                    (False,"INDEPENDENT_FROZEN_OBSTACLE_SEARCH_ORIGIN_MISMATCH"))
        q=deepcopy(e2);z=q["execution_binding"]["first_obstacle"]
        z["search_origin"]-=.1
        q["adapter_source_binding"]["obstacle_search_origin"]=z["search_origin"]
        q["execution_binding"]["source"]=q["adapter_source_binding"]
        self.assertEqual(audit_execution_binding(q,require_actual_source=False),
            (False,"INDEPENDENT_FROZEN_OBSTACLE_PATH_ORIGIN_MISMATCH"))
        q=deepcopy(gp);q["execution_binding"]["first_obstacle"]["signal_idx"]+=1
        self.assertEqual(audit_execution_binding(q,require_actual_source=False),
            (False,"INDEPENDENT_FROZEN_OBSTACLE_SIGNAL_INDEX_MISMATCH"))
