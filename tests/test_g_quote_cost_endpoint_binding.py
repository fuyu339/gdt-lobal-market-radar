"""Synthetic real G adapter and exact typed spread/reference endpoint evidence."""
from dataclasses import replace
from copy import deepcopy
import unittest
from tests import test_production_g_adapter as fixture
from test_production_g import gr_rows,gb_rows,mirror
from test_production_cost_basis import sample
from src.production.integration.g_adapter import run_g_adapter,decision_plan_from_g_event,prefix_digest
from src.production.integration.formal_rr_join import verify_join_for_plan,classify_bound_plan


def case(path):
    req=fixture.make()
    paths={"G1":(gr_rows(),"support","ask",102.6),"G2":(mirror(gr_rows()),"resistance","bid",97.4),
           "G3":(gb_rows(),"resistance","ask",101.5),"G4":(mirror(gb_rows()),"support","bid",98.5)}
    rows,role,side,reference=paths[path];short=side=="bid"
    b=req.frame.bars.copy();b.loc[:,["open","high","low","close"]]=rows
    zone=replace(req.zone.zone,lower=100 if short else 99.5,upper=100.5 if short else 100,role=role)
    archive=replace(req.zone,zone=zone,prefix_sha256=prefix_digest(b,44))
    obstacle=replace(req.obstacles.obstacles[0],lower=89.6 if short else 110,
        upper=90 if short else 110.4,role="support" if short else "resistance")
    obs=replace(req.obstacles,obstacles=(obstacle,),prefix_sha256=prefix_digest(b,45))
    q=replace(req.quote,side=side,quote=replace(req.quote.quote,quote_source="synthetic G quote",
        reference_price=reference,current_price=reference,
        cost_basis=sample(instrument_id="G11",direction="short" if short else "long",source="fixture verified costs")))
    env={t:"down" if short else "up" for t in ("MN","W1","D1")}
    req=replace(req,frame=replace(req.frame,bars=b),zone=archive,obstacles=obs,quote=q,environment=env,path=path)
    baseline=run_g_adapter(req);assert baseline.eligible is True,baseline.reject_reasons
    return req,baseline.events[path]


class GQuoteCostEndpoints(unittest.TestCase):
    def test_actual_endpoint_spread_mismatch_not_ignored(self):
        req=fixture.make()
        # A claimed independently verified .02 spread must not be applied to
        # a supplied current two-sided quote with .10 spread.
        bad=replace(req,quote=replace(req.quote,current_bid=102.50,current_ask=102.60))
        out=run_g_adapter(bad)
        self.assertEqual(out.status,'BLOCKED')
        self.assertEqual(out.evidence['formal_path_rr_evidence']['synthetic_classification'],'UNKNOWN')

    def test_exact_reference_and_current_spread_valid_and_mutated(self):
        req=fixture.make()
        q=replace(req.quote,reference_bid=102.58,reference_ask=102.6,current_bid=102.58,current_ask=102.6)
        good=run_g_adapter(replace(req,quote=q))
        self.assertTrue(good.eligible)
        rr=good.evidence['formal_path_rr_evidence']
        self.assertEqual(rr['synthetic_classification'],'QUALIFIED')
        self.assertAlmostEqual(rr['synthetic_net_RR'],1.9605894448252328)
        p=decision_plan_from_g_event(good.events['G1'],evidence=good.evidence)
        self.assertTrue(verify_join_for_plan(p,allow_synthetic=True)['gate'])
        for kw in ({'reference_bid':102.5},{'current_bid':102.5},{'current_ask':102.61},
                   {'reference_ask':102.61},{'reference_bid':False},{'reference_bid':'102.58'},
                   {'reference_bid':None}):
            with self.subTest(kw=kw):
                out=run_g_adapter(replace(req,quote=replace(q,**kw)))
                self.assertEqual(out.status,'BLOCKED')
        forged=deepcopy(p)
        forged['adapter_source_binding']['quote_cost_endpoints']['reference_bid']=102.5
        forged['execution_binding']['source']=forged['adapter_source_binding']
        bad=classify_bound_plan(forged,synthetic=True,obstacle_complete=True,protection_verified=True,
          entry_reference_verified=True,cost_review_status='SYNTHETIC_VERIFIED')
        self.assertEqual(bad['synthetic_classification'],'UNKNOWN')


    def test_four_g_directional_paths_check_both_endpoints(self):
        for path in ('G1','G2','G3','G4'):
            req,_=case(path)
            q=req.quote;p=q.quote.reference_price
            bid,ask=(p,p+.02) if q.side=='bid' else (p-.02,p)
            bound=replace(req,quote=replace(q,reference_bid=bid,reference_ask=ask,current_bid=bid,current_ask=ask))
            with self.subTest(path=path):
                good=run_g_adapter(bound)
                self.assertTrue(good.eligible)
                self.assertEqual(good.evidence['formal_path_rr_evidence']['synthetic_classification'],'QUALIFIED')
                # Incorrect opposite side may not be ignored even when the
                # executable-side price is unaltered.
                mutation={'reference_ask':ask+.08} if q.side=='bid' else {'reference_bid':bid-.08}
                bad=run_g_adapter(replace(bound,quote=replace(bound.quote,**mutation)))
                self.assertEqual(bad.status,'BLOCKED')
                self.assertEqual(bad.evidence['formal_path_rr_evidence']['synthetic_classification'],'UNKNOWN')
