from dataclasses import replace
import unittest
import numpy as np
import pandas as pd
from tests import test_pa_typed_execution_clock as prior
from src.production.integration.pa_adapter import historical_prefix_digests

class TypedPASource(unittest.TestCase):
    def fixture(self):
        x=prior.PATypedExecutionClock();frames,a,h,c,i,_,arch,tc=x.fixture(100.45);s=1/100.45
        for f in frames.values():f[['open','high','low','close']]*=s
        zone=lambda z:replace(z,zone_lower=z.zone_lower*s,zone_upper=z.zone_upper*s)
        h=replace(h,zone=zone(h.zone),parent_zone=zone(h.parent_zone),obstacles=tuple(replace(o,lower=o.lower*s,upper=o.upper*s)for o in h.obstacles),
                  prior_prefix_digests=historical_prefix_digests(frames,h.prior_as_of),signal_prefix_digests=historical_prefix_digests(frames,h.signal_as_of))
        f=frames['D1'];sig=f.index[i];nextbar=sig+pd.Timedelta(days=1);cut=nextbar+pd.Timedelta(minutes=10)
        row=f.iloc[[-1]].copy();row.index=pd.DatetimeIndex([nextbar]);row[['open','high','low','close']]=[100.4*s,100.6*s,100.3*s,1.0]
        row['bar_start']=sig;row['bar_end']=row['published_at']=nextbar
        frames={**frames,'D1':pd.concat((f,row))};qb=arch.quotes*s;qb.index=pd.DatetimeIndex([qb.index[0],cut])
        b=replace(c.cost_basis,observed_spread=c.cost_basis.observed_spread*s,components={k:replace(v,win=v.win*s,loss=v.loss*s)for k,v in c.cost_basis.components.items()})
        c=replace(c,tick=c.tick*s,atr20_before=c.atr20_before*s,analysis_cutoff=cut,quote=replace(c.quote,buy=c.quote.buy*s,sell=c.quote.sell*s,observed_at=cut),
                  cost_basis=b,cost_win=c.cost_win*s,cost_loss=c.cost_loss*s,path_references={k:replace(v,price=v.price*s)for k,v in c.path_references.items()})
        return x,(frames,a,h,c,i,cut,replace(arch,quotes=qb,known_through=cut,verified_at=cut),replace(tc,basis=b,valid_through=cut,verified_at=cut))
    def test_numeric_prefix_and_current_path_unchanged(self):
        x,fixture=self.fixture();h=fixture[2]
        self.assertEqual(h.prior_prefix_digests['D1'],'a7cb4557921d0c3ace9608e076d63302a0fab96ac30620018e3458b46d7e4f4f')
        self.assertEqual(h.signal_prefix_digests['D1'],'00141b8b5e0a646175e2aee0fad81491ec758e8e0cf8b392d7e50a7ca3892b41')
        r=x.run_typed(fixture);j=r['formal_path_rr_evidence']['E1']
        self.assertEqual(j['synthetic_classification'],'QUALIFIED')
        self.assertAlmostEqual(j['synthetic_net_RR'],2.2802547770700374)
    def test_new_completed_snapshot_bar_outside_prior_pins_is_still_typed(self):
        x,fixture=self.fixture();frames,a,h,c,i,cut,arch,tc=fixture
        for value in (True,np.bool_(True),'1.0','1',float('inf'),pd.NA):
            with self.subTest(kind=type(value).__name__):
                q=frames['D1'].copy();q['close']=q['close'].astype(object);q.iloc[-1,q.columns.get_loc('close')]=value
                ff={**frames,'D1':q}
                self.assertEqual(historical_prefix_digests(ff,h.prior_as_of),h.prior_prefix_digests)
                self.assertEqual(historical_prefix_digests(ff,h.signal_as_of),h.signal_prefix_digests)
                r=x.run_typed((ff,a,h,c,i,cut,arch,tc))
                self.assertEqual(r['status'],'NOT_RUN',r['reasons'])
                self.assertIn('D1_APPROVED_TYPED_OHLC_INVALID',r['reasons'])
                self.assertFalse(r['candidate_evaluated'])
                self.assertEqual(r['plans'],[])
                self.assertEqual(r['formal_path_rr_evidence'],{})
                self.assertEqual(r['formal_path_rr_state'],'UNKNOWN_UNLESS_COMPLETED_ADAPTER_PATH_JOIN')
        q=pd.concat([frames['D1'],frames['D1'][['close']]],axis=1)
        r=x.run_typed(({**frames,'D1':q},a,h,c,i,cut,arch,tc))
        self.assertEqual(r['status'],'NOT_RUN');self.assertIn('D1_APPROVED_PROVENANCE_COLUMNS_DUPLICATE',r['reasons'])
