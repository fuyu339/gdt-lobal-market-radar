"""Chapter 31/29 causal transport tests on unchanged synthetic adapter fixtures.

No production source, market return, M5, or independent history admission.
"""
from copy import deepcopy
from dataclasses import replace
from unittest import TestCase
from src.production.decisions import combine_asset,rank_boards,assess_plan
from src.production.decisions.score import score_receipt,recompute_score,audit_execution_binding
from src.production.integration.g_adapter import run_g_adapter,decision_plan_from_g_event
from src.production.g import FrozenZone,Obstacle,replay_g
from test_production_g_adapter import make
from test_production_g import COMMON,ENV,gr_rows,toframe,make_quote
from test_production_pa_g_scope import shared_fixture


class ScoreProofTests(TestCase):
    def test_actual_G_adapter_uses_same_original_points_for_uppercase_direction(self):
        req=make()
        low=run_g_adapter(req)
        upper=run_g_adapter(replace(req,environment={k:v.upper() for k,v in req.environment.items()}))
        self.assertTrue(low.eligible);self.assertTrue(upper.eligible)
        e=upper.events["G1"]
        self.assertEqual(e.score,low.events["G1"].score)
        self.assertEqual(e.score_breakdown["environment"],20)
        self.assertEqual(recompute_score(e.score_receipt),e.score_receipt)
        unknown=run_g_adapter(replace(req,environment={"MN":"RANGE_OR_TRANSITION","W1":"RANGE","D1":"UP"}))
        self.assertEqual(unknown.status,"COMPLETE")
        v=unknown.events["G1"].score_receipt
        self.assertEqual(v["points"]["environment"],10)
        self.assertEqual(v["criterion_evidence"]["environment.MN"],"UNKNOWN")
        self.assertEqual(v["criterion_evidence"]["environment.W1"],"RANGE")
        opposite=run_g_adapter(replace(req,environment={"MN":"DOWN","W1":"RANGE","D1":"UP"}))
        self.assertEqual(opposite.events["G1"].score_receipt["points"]["environment"],10)
        self.assertEqual(opposite.events["G1"].score_receipt["criterion_evidence"]["environment.MN"],"OPPOSITE")

    def test_unverified_rr_and_quote_are_not_known_score_or_terminal_failure(self):
        bars=toframe(gr_rows());z=FrozenZone("z",99.5,100,"support",3,44,"D1",4.5,True)
        obstacles=(Obstacle("first",110,110.4,"resistance",4,"horizontal",True,40,True),)
        def run(q):
            return replay_g(bars,z,obstacles,instrument="XAU/USD",timeframe="D1",tick_size=.01,
                    quote=q,common=COMMON,environment=ENV,obstacles_complete=True,history_complete=True)["G1"]
        missing=run(make_quote(102.6,costs_verified=None,idx=len(bars)))
        self.assertIsNotNone(missing.rr_net) # diagnostic only
        self.assertEqual(missing.score_receipt["criterion_evidence"]["net_rr"],"UNKNOWN")
        self.assertEqual(missing.score_breakdown["net_rr"],0)
        self.assertIsNone(missing.gates["score_70"])
        p=decision_plan_from_g_event(missing)
        self.assertIsNone(p["score"]);self.assertFalse(p["score_verified"])
        self.assertIsNone(p["rr_net"]);self.assertIsNotNone(p["rr_estimated"])
        self.assertEqual(p["status"],"UNKNOWN")
        # A later unverified numeric price through stop is not a terminal
        # fact. Same price with verified quote does establish protection hit.
        unverified=run(make_quote(102.6,current=97,quote_verified=None,idx=len(bars)))
        verified=run(make_quote(102.6,current=97,idx=len(bars)))
        self.assertNotIn(unverified.status,{"COMPLETED","INVALID","MISSED","EXPIRED"})
        self.assertIsNone(unverified.gates.get("price_order"))
        self.assertEqual(verified.status,"INVALID")
        q=decision_plan_from_g_event(unverified)
        self.assertEqual(q["status"],"UNKNOWN");self.assertIsNone(q["common"]["active_lifecycle"])

    def test_unchanged_shared_fixture_independent_scores_rr_and_or_recompute(self):
        pa,g,asset=shared_fixture()
        self.assertEqual(pa["status"],"RUN")
        self.assertTrue(g.eligible)
        gp=decision_plan_from_g_event(g.events["G1"],evidence=g.evidence)
        pp=next(p for p in pa["plans"] if p["status"]=="ELIGIBLE")
        a={**asset,"snapshot_id":"snapshot","pool":"global","pa_status":"UNKNOWN","g_status":"UNKNOWN"}
        for p in (pp,gp):
            self.assertEqual(recompute_score(p["score_receipt"]),p["score_receipt"])
            self.assertIs(audit_execution_binding(p,require_actual_source=False)[0],True)
            self.assertTrue(assess_plan(a,p,allow_synthetic=True)["eligible"])
            self.assertNotEqual(assess_plan(a,p)["eligible"],True)
        result=combine_asset(a,[pp,gp],allow_synthetic=True)
        self.assertEqual(sorted(p["score"] for p in result["qualified_plans"]),[72,77])
        self.assertEqual(result["rank_score"],77)
        self.assertEqual(result["method_label"],"老耿交易法＋裸K线交易法")
        self.assertEqual(rank_boards([result])["counts"]["global_opportunities"],1)

    def test_tampered_component_target_cost_scope_rejected_without_suppressing_other_method(self):
        pa,g,asset=shared_fixture()
        p=next(p for p in pa["plans"] if p["status"]=="ELIGIBLE")
        good=decision_plan_from_g_event(g.events["G1"],evidence=g.evidence)
        a={**asset,"snapshot_id":"snapshot","pool":"global","pa_status":"UNKNOWN","g_status":"UNKNOWN"}
        cases={}
        x=deepcopy(good);x["score_details"]["environment"]+=1;cases["score_total"]=x
        x=deepcopy(good);inp={**x["score_receipt"]["inputs"],"periods":{"MN":"DOWN","W1":"DOWN","D1":"DOWN"}}
        x["score_receipt"]=score_receipt(**inp);x["score"]=x["score_receipt"]["score"]
        x["score_details"]["score"]=x["score"];x["score_details"]["environment"]=x["score_receipt"]["points"]["environment"]
        cases["self_recomputed_score"]=x # original adapter input commitment unchanged
        x=deepcopy(good);x["rr_net"]+=1;cases["rr_net"]=x
        x=deepcopy(good);x["execution_binding"]["cost_win"]+=.1;cases["cost"]=x
        x=deepcopy(good);x["first_obstacle_id"]="farther-than-frozen";cases["first_obstacle"]=x
        x=deepcopy(good);x["execution_binding"]["scope"]["path_id"]="G4";cases["path_scope"]=x
        x=deepcopy(good);x["execution_binding"]["current_quote"]=x["stop"]-.01;cases["hidden_stop_price"]=x
        for name,bad in cases.items():
            with self.subTest(name=name):
                out=combine_asset(a,[p,bad],allow_synthetic=True)
                self.assertTrue(out["eligible"])
                self.assertEqual(out["method_label"],"裸K线交易法")
                self.assertEqual(out["rank_score"],72)
                rejected=next(v for v in out["plans"] if v["method"]=="G")
                self.assertIsNot(rejected["eligible"],True)
                self.assertIsNone(rejected["score"])
                self.assertFalse(rejected["score_verified"])
        missing_common=combine_asset({**a,"checks_passed":None},[p,good],allow_synthetic=True)
        self.assertIsNone(missing_common["eligible"])
        self.assertTrue(all(x["score"] is None for x in missing_common["plans"]))
