import unittest
from dataclasses import replace
from src.production.costs import CostComponent,CostBasis,review_cost_basis,validate_cost_basis,rr_metrics

def sample(kind="SYNTHETIC", direction="long", instrument_id="G04", source="fixture"):
    side=("ask","bid") if direction=="long" else ("bid","ask")
    costs={k:CostComponent(0,0,"NOT_APPLICABLE","explicit synthetic N/A")
           for k in ("financing","overnight","tax")}
    costs.update(spread=CostComponent(0,0,"APPLICABLE","already included in two-sided quote"),
                 commission=CostComponent(.03,.03,"APPLICABLE","synthetic tariff"),
                 slippage=CostComponent(.02,.02,"APPLICABLE","synthetic execution cost"))
    return CostBasis(instrument_id,direction,source,kind,*side,True,.02,costs)

class CostBasisTest(unittest.TestCase):
    def test_spread_once_and_scope(self):
        b=sample()
        self.assertEqual(review_cost_basis(b).status,"SYNTHETIC_VERIFIED")
        opts=dict(expected_win=.05,expected_loss=.05,expected_source="fixture",instrument_id="G04",direction="long")
        self.assertIs(validate_cost_basis(b,**opts),False)
        self.assertIs(validate_cost_basis(b,**opts,allow_synthetic=True),True)
        self.assertIs(validate_cost_basis(b,**{**opts,"instrument_id":"G11"},allow_synthetic=True),False)
        twice=replace(b,components={**b.components,"spread":CostComponent(.02,.02,"APPLICABLE","already in quotes")})
        self.assertIn("DOUBLE_COUNTED_EMBEDDED_SPREAD",review_cost_basis(twice).reasons)
        self.assertEqual(review_cost_basis(replace(b,exit_side="ask")).status,"INVALID")
    def test_missing_cost_is_unknown_not_zero(self):
        b=sample()
        absent=replace(b,components={k:v for k,v in b.components.items() if k!="overnight"})
        self.assertEqual(review_cost_basis(absent).status,"UNKNOWN")
        self.assertIsNone(rr_metrics(direction="long",plan_entry=102,reference_price=102,current_price=103,
                                    stop=100,target=110,cost_basis=absent)["RR_net"])
        self.assertIsNone(validate_cost_basis(sample("RESEARCH_ESTIMATE"),expected_win=.05,expected_loss=.05,
                                             expected_source="fixture"))
    def test_all_rr_variants_long_short_and_estimation(self):
        r=rr_metrics(direction="long",plan_entry=102,reference_price=102,current_price=103,stop=100,target=110,
                     legal_plan_rrs=[4,5],rr_standard=1.6,cost_basis=sample("RESEARCH_ESTIMATE"))
        self.assertEqual([r[k] for k in ("RR_standard","RR_plan","RR_best","RR_current")],[1.6,4,5,7/3])
        self.assertAlmostEqual(r["RR_net"],6.95/3.05)
        self.assertEqual(r["net_status"],"ESTIMATED")
        r=rr_metrics(direction="short",plan_entry=108,reference_price=108,current_price=107,stop=110,target=100,
                     legal_plan_rrs=[4],cost_basis=sample(direction="short"))
        self.assertIsNone(r["RR_standard"])
        self.assertEqual(r["RR_current"],7/3)
        self.assertAlmostEqual(r["RR_net"],6.95/3.05)
        self.assertEqual(r["net_status"],"SYNTHETIC_VERIFIED")

    def test_production_archive_refuses_explicit_synthetic_cost(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from src.production.reporting import archive_report
        with TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,"synthetic evidence"):
                archive_report({"core_rows":[{"plans":[{"cost_evidence_kind":"SYNTHETIC"}]}]},Path(temp))
            self.assertEqual(list(Path(temp).iterdir()),[])
