"""Real PA synthetic typed archive, reject boolean/coercion as executable quote."""
import unittest
from dataclasses import replace
import pandas as pd
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.integration.automatic_strategy import _quote_prefix


class QuoteSourceNumericType(unittest.TestCase):
    def test_typed_PA_actual_kernel_boolean_bid_cannot_qualify(self):
        from tests.test_pa_typed_execution_clock import PATypedExecutionClock
        x=PATypedExecutionClock();frames,a,h,c,i,cut,arch,tc=x.fixture(100.45);s=1/100.43
        for f in frames.values():f[['open','high','low','close']]*=s
        def zone(z):return replace(z,zone_lower=z.zone_lower*s,zone_upper=z.zone_upper*s)
        h=replace(h,zone=zone(h.zone),parent_zone=zone(h.parent_zone),
            obstacles=tuple(replace(o,lower=o.lower*s,upper=o.upper*s)for o in h.obstacles),
            prior_prefix_digests=historical_prefix_digests(frames,h.prior_as_of),
            signal_prefix_digests=historical_prefix_digests(frames,h.signal_as_of))
        qb=arch.quotes*s
        b=replace(c.cost_basis,observed_spread=c.cost_basis.observed_spread*s,
            components={k:replace(v,win=v.win*s,loss=v.loss*s)for k,v in c.cost_basis.components.items()})
        c=replace(c,tick=c.tick*s,atr20_before=c.atr20_before*s,quote=replace(c.quote,buy=c.quote.buy*s,sell=c.quote.sell*s),
            cost_basis=b,cost_win=c.cost_win*s,cost_loss=c.cost_loss*s,path_references={k:replace(v,price=v.price*s)for k,v in c.path_references.items()})
        for boolean in (False,True):
            q=qb.astype(object)
            if boolean:q['bid']=[True,True]
            r=x.run_typed((frames,a,h,c,i,cut,replace(arch,quotes=q),replace(tc,basis=b)))
            e=r['formal_path_rr_evidence']['E1']
            self.assertIsNone(e['formal_rr_pass']);self.assertIsNone(e['formal_net_RR'])
            if boolean:
                self.assertEqual(e['synthetic_classification'],'UNKNOWN');self.assertIsNone(e['synthetic_net_RR'])
            else:
                self.assertEqual(e['synthetic_classification'],'QUALIFIED');self.assertAlmostEqual(e['synthetic_net_RR'],2.2802547770700246)
            print('PA_TYPED_QUOTE_BOOLEAN',boolean,e['synthetic_classification'],e['synthetic_net_RR'])

    def test_shared_prefix_rejects_duplicate_and_string_columns(self):
        from tests.test_pa_typed_execution_clock import PATypedExecutionClock
        _,a,_,_,_,cut,arch,_=PATypedExecutionClock().fixture(100.45)
        for frame in (pd.concat([arch.quotes,arch.quotes[['bid']]],axis=1),arch.quotes.astype(str)):
            with self.assertRaises(ValueError):
                _quote_prefix(replace(arch,quotes=frame),a,arch.timeframe,cut,True)
