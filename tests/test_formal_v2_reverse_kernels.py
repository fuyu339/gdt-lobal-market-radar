"""V2 generates obstacle archives before genuine frozen V6 synthetic replay."""
from dataclasses import replace
from unittest import TestCase
import pandas as pd
from src.production.structure.formal_obstacle_v2 import Root, Member, Universe, PERIODS
from src.production.structure.formal_replay import _availability_digests
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.integration.g_adapter import decision_plan_from_g_event
from src.production.integration.formal_v2_kernels import run_synthetic_pa_v2,run_synthetic_g_v2
from tests.test_formal_obstacle_v2 import rows,H
import tests.test_pa_typed_execution_clock as pa_fixture
from tests.test_production_pa_adapter import add_meta
from tests.test_g_verified_live_quote_path_1415 import case
from tests.test_g_typed_archive_lifecycle_binding import typed

def universe(frames,t,inst,snapshot,tf,origin,target):
    prefix=historical_prefix_digests(frames,t)
    avail=_availability_digests({k:f.loc[f.index<=t]for k,f in frames.items()},t,t)
    root=Root(snapshot,inst,tf,str(t),str(t),str(t),str(t),"synthetic-registry",H,tuple(prefix.items()),tuple(avail.items()),H)
    return rows(Universe(root,(),(origin,target),(),()))

class TestV2ReverseKernels(TestCase):
    def test_pa_generated_archive_v6(self):
        f,a,h,c,i,cut,arc,cost=pa_fixture.PATypedExecutionClock().fixture(100.45)
        t=h.signal_as_of
        f["H4"]=add_meta([(101.,101.2,100.8,101.)]*300,t,"H4")
        a={**a,"periods":{**a["periods"],"H4":{"approved":True,"source_id":"synthetic_source"}}}
        h=replace(h,prior_prefix_digests=historical_prefix_digests(f,h.prior_as_of),signal_prefix_digests=historical_prefix_digests(f,t))
        z=h.zone;o=h.obstacles[0]
        origin=Member(z.zone_id,z.zone_version,"horizontal",z.timeframe,z.kind,True,str(z.created_at),str(z.confirmed_at),str(z.confirmed_at),(z.zone_lower,z.zone_upper),H,("origin",),z.zone_stars)
        target=Member(o.obstacle_id,1,"density",h.execution_timeframe,o.kind,True,str(o.created_at),str(o.confirmed_at),str(o.confirmed_at),(o.lower,o.upper),H,("target",),o.stars)
        u=universe(f,t,a["instrument_id"],h.snapshot_id,h.execution_timeframe,origin,target)
        h=replace(h,obstacles=())
        def execute(u):return run_synthetic_pa_v2(u,f,a,i,"long",c,h,as_of=cut,quote_archive=arc,timed_cost=cost)
        out=execute(u);self.assertEqual(out["status"],"SYNTHETIC_KERNEL_RUN",out["reason"])
        p=out["kernel_result"]["formal_path_rr_evidence"]["E1"]
        self.assertEqual(p["synthetic_classification"],"QUALIFIED")
        self.assertIsNone(p["formal_net_RR"])
        plan=next(x for x in out["kernel_result"]["observed_plans"] if x["path_id"]=="E1")
        self.assertEqual(plan["execution_binding"]["first_obstacle"]["kind"],"density")
        self.assertEqual(execute(replace(u,root=replace(u.root,lane="ACTUAL_REVIEW_ONLY")))["reason"],"V2_ACTUAL_REGISTRY_AUTHORITY_NOT_ESTABLISHED")
        bad=replace(u,root=replace(u.root,prefix_digests=tuple((p,H)for p in PERIODS)))
        self.assertEqual(execute(bad)["reason"],"V2_EXACT_SOURCE_PREFIX_MISMATCH")

    def test_g_generated_archive_v6(self):
        req,_=case("G1");r=req.quote.quote.reference_price;req,_=typed(req,[(r-.02,r),(r-.02,r)])
        b=req.frame.bars;t=req.obstacles.as_of;z=req.zone.zone;o=req.obstacles.obstacles[0]
        f={p:add_meta([(101.,101.2,100.8,101.)]*5,t,p)for p in PERIODS if p!=req.frame.timeframe};f[req.frame.timeframe]=b
        zclock=str(b.index[z.frozen_idx]);oclock=str(b.index[o.available_idx])
        origin=Member(z.zone_id,z.version,"horizontal",z.period,z.role,True,zclock,zclock,zclock,(z.lower,z.upper),H,("origin",),z.stars)
        target=Member(o.obstacle_id,1,"density",req.frame.timeframe,o.role,True,oclock,oclock,oclock,(o.lower,o.upper),H,("target",),o.stars)
        u=universe(f,t,req.frame.instrument_id,req.frame.snapshot_id,req.frame.timeframe,origin,target)
        req=replace(req,obstacles=replace(req.obstacles,obstacles=()))
        out=run_synthetic_g_v2(u,f,req);self.assertEqual(out["status"],"SYNTHETIC_KERNEL_RUN",out["reason"])
        g=out["kernel_result"]
        plan=decision_plan_from_g_event(g.events["G1"],evidence=g.evidence)
        self.assertEqual(plan["formal_path_rr_evidence"]["synthetic_classification"],"QUALIFIED")
        self.assertIsNone(plan["formal_path_rr_evidence"]["formal_net_RR"])
        self.assertEqual(plan["execution_binding"]["first_obstacle"]["kind"],"density")
        self.assertEqual(run_synthetic_g_v2(replace(u,root=replace(u.root,lane="ACTUAL_REVIEW_ONLY")),f,req)["reason"],"V2_ACTUAL_REGISTRY_AUTHORITY_NOT_ESTABLISHED")
