"""Real PA synthetic threshold control and shared mirrored spread review."""
import unittest
from dataclasses import replace
from tests.test_production_cost_basis import sample
from tests.test_pa_typed_execution_clock import PATypedExecutionClock
from src.production.costs import CostComponent,review_cost_basis,rr_metrics


class NonembeddedSpreadBinding(unittest.TestCase):
    def test_mirrored_win_loss_must_cover_observed_spread(self):
        for direction in ('long','short'):
            basis=sample(direction=direction)
            for win,loss in ((.000001,.02),(.02,.000001),(.000001,.000001),(.0,.02)):
                altered=replace(basis,spread_embedded=False,
                    components={**basis.components,'spread':CostComponent(win,loss,'APPLICABLE','synthetic independent spread')})
                r=review_cost_basis(altered)
                self.assertEqual(r.status,'INVALID')
                self.assertIn('UNACCOUNTED_NONEMBEDDED_SPREAD',r.reasons)
                self.assertIsNone(r.win);self.assertIsNone(r.loss)
            exact=replace(basis,spread_embedded=False,components={**basis.components,
                'spread':CostComponent(.02,.02,'APPLICABLE','synthetic independent spread')})
            self.assertEqual(review_cost_basis(exact).status,'SYNTHETIC_VERIFIED')
            self.assertAlmostEqual(review_cost_basis(exact).win,.07)
            self.assertEqual(review_cost_basis(basis).status,'SYNTHETIC_VERIFIED')
            self.assertAlmostEqual(review_cost_basis(basis).win,.05)

    def test_pa_same_typed_path_cannot_pass_1_5_by_token_spread_deduction(self):
        x=PATypedExecutionClock();f=x.fixture(100.93);_,_,_,c,_,_,_,tc=f
        for spread,classification in ((.000001,'UNKNOWN'),(.02,'PROVED_NEGATIVE')):
            b=replace(c.cost_basis,spread_embedded=False,components={**c.cost_basis.components,
                'spread':CostComponent(spread,spread,'APPLICABLE','synthetic nonembedded spread')})
            r=review_cost_basis(b)
            # Keep requested full typed cost totals, even when the evidence
            # reviewer rejects them; downstream values cannot override it.
            total=sum(v.win for v in b.components.values())
            o=x.run_typed(f,context=replace(c,cost_basis=b,cost_win=total,cost_loss=total),
                          cost=replace(tc,basis=b))
            j=o['formal_path_rr_evidence']['E1']
            self.assertEqual(j['synthetic_classification'],classification)
            self.assertIsNone(j['formal_rr_pass'])
            if spread==.02:
                self.assertAlmostEqual(j['synthetic_net_RR'],1.487922705314004)
            else:
                self.assertEqual(r.status,'INVALID')
                self.assertIsNone(j['synthetic_net_RR'])
            print('SYNTHETIC_PA_NONEMBEDDED_SPREAD',spread,r.status,classification,j['synthetic_net_RR'])

