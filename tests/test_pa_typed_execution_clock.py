"""Existing genuine synthetic PA engine exercised with exact typed archives."""
import unittest
from dataclasses import replace
import pandas as pd
from tests import test_production_pa_adapter as prior
from src.production.integration.pa_adapter import evaluate_pa_adapter
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput
from src.production.pa import EntryEvidence


class PATypedExecutionClock(unittest.TestCase):
    def fixture(self,buy):
        f,a,h,c,i,cut=prior.setup();signal=f['D1'].index[i]
        t=signal+pd.Timedelta(minutes=2)
        q=pd.DataFrame({'bid':[100.43,buy-.02],'ask':[100.45,buy]},
                       index=pd.DatetimeIndex([t,cut]))
        quote=QuoteArchiveInput(q,'G04','D1','synthetic_source','SYNTHETIC',signal,cut,cut,True,True)
        cost=TimedCostInput(c.cost_basis,signal,cut,cut)
        c=replace(c,quote=replace(c.quote,buy=buy,sell=buy-.02),
                  path_references={'E1':EntryEvidence(100.45,t,quote.source,True,True)})
        return f,a,h,c,i,cut,quote,cost

    def run_typed(self,fixture,**kwargs):
        f,a,h,c,i,cut,quote,cost=fixture
        return evaluate_pa_adapter(f,a,a['snapshot_id'],i,'long',kwargs.get('context',c),h,as_of=cut,
            synthetic_fixture=kwargs.get('synthetic',True),quote_archive=kwargs.get('quote',quote),
            timed_cost=kwargs.get('cost',cost))

    def assert_bound(self,out,classification,expected):
        x=out['formal_path_rr_evidence']['E1'];clock=out['pa_execution_clock_evidence']['E1']
        self.assertEqual(x['synthetic_classification'],classification);self.assertAlmostEqual(x['synthetic_net_RR'],expected)
        self.assertIsNone(x['formal_rr_pass']);self.assertIsNone(x['formal_net_RR']);self.assertIsNone(x['actual_known_at'])
        self.assertFalse(clock['actual_clock_verified']);self.assertEqual(clock['lane'],'SYNTHETIC_ONLY')
        self.assertEqual(clock['quote_side'],'ask');self.assertIsNone(clock['actual_fill'])
        plan=next(p for p in out['observed_plans']if p['path_id']=='E1')
        self.assertEqual(plan['adapter_source_binding']['pa_execution_clock_sha256'],clock['receipt_sha256'])
        self.assertEqual(plan['execution_binding']['source'],plan['adapter_source_binding'])
        self.assertEqual(plan['formal_path_rr_evidence'],x)
        self.assertIsNone(clock['formal_trade_eligible'])

    def test_bound_positive_negative_and_path_unknown(self):
        x=self.run_typed(self.fixture(100.45));self.assert_bound(x,'QUALIFIED',2.280254777070064)
        y=self.run_typed(self.fixture(103.45));self.assert_bound(y,'PROVED_NEGATIVE',.12691466083150868)
        self.assertEqual(y['formal_path_rr_evidence']['E2']['synthetic_classification'],'UNKNOWN')
        self.assertEqual(y['result']['eligible'],'UNKNOWN')
        print('PA_TYPED_SOURCE_CLOCK_SYNTHETIC',x['formal_path_rr_evidence']['E1']['synthetic_net_RR'],
              y['formal_path_rr_evidence']['E1']['synthetic_net_RR'],'E2_UNKNOWN')

    def test_later_quote_expired_cost_missing_source_and_wrong_lane(self):
        fixture=self.fixture(100.45);f,a,h,c,i,cut,quote,cost=fixture
        # Same price at a later observation is not the first available.
        later=replace(c,path_references={'E1':replace(c.path_references['E1'],observed_at=cut)})
        # Quote source/side mismatch, cost effective window expired, absent
        # archive, and forged completeness all fail closed.
        cases=[('LATER',{'context':later}),('EXPIRED_COST',{'cost':replace(cost,valid_through=cut-pd.Timedelta(seconds=1))}),
               ('MISSING_COST',{'cost':None}),('INCOMPLETE_QUOTE',{'quote':replace(quote,complete_verified=False)}),
               ('SOURCE_MISMATCH',{'quote':replace(quote,source='other')})]
        for label,mods in cases:
            with self.subTest(label=label):
                r=self.run_typed(fixture,**mods);rr=r['formal_path_rr_evidence']['E1']
                self.assertEqual(rr['synthetic_classification'],'UNKNOWN')
                self.assertIsNone(rr['formal_net_RR']);self.assertIsNone(rr['synthetic_net_RR'])
                self.assertEqual(r['pa_execution_clock_evidence']['E1']['status'],'UNKNOWN')
        actual=self.run_typed(fixture,synthetic=False)
        self.assertEqual(actual['status'],'NOT_RUN')
        self.assertFalse(actual['plans'])
        self.assertIsNone(actual['formal_path_rr_evidence']['E1']['formal_rr_pass'])
        print('PA_TYPED_CLOCK_FAIL_CLOSED',len(cases),'SYNTHETIC_ACTUAL_LANE_REJECTED')
