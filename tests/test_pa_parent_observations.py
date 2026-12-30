"""Original PA labels: synthetic math only; no real market authority."""
from dataclasses import replace
from unittest import TestCase
import pandas as pd
from tests.test_pa_historical_lifecycle_bridge import fixture,append,step
from tests.test_pa_e1_lifecycle_bridge import quote_decision
from src.production.integration.pa_historical_lifecycle import birth_pa_paths,replay_pa_closes
from src.production.integration.pa_adapter import evaluate_pa_adapter,historical_prefix_digests
from src.production.integration.pa_e1_lifecycle import replay_pa_e1
from src.production.integration.pa_parent_observations import parent_observations
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput
from src.production.pa import EntryEvidence


class PAParentObservationsTests(TestCase):
    def test_original_three_close_check_bound_to_same_parent_and_no_synthetic_promotion(self):
        for price,expected in ((100.45,'FALSE'),(100.15,'TRUE')):
            with self.subTest(price=price):
                f,a,h,c,s=fixture()
                b=birth_pa_paths(f,a,s,c,h,synthetic_fixture=True)
                sig=f['D1'].index[-1];k=sig+pd.Timedelta(minutes=10)
                q=pd.DataFrame({'bid':[price-.02,price-.02],'ask':[price,price]},index=[sig+pd.Timedelta(minutes=2),k])
                ds=[quote_decision(f,c,sig,k,q)];ff=f
                for i in range(2):
                    ff=append(ff,[100.6,101.,100.1,100.7]);end=ff['D1'].index[-1]
                    q=q.copy();q.loc[end]=[price-.02,price]
                    ds.append(quote_decision(ff,c,sig,end,q,calendar=step(ff).calendar))
                r=replay_pa_e1(f,a,s,c,h,tuple(ds),synthetic_fixture=True)
                self.assertEqual(r['technical_state'],'CURRENT',r)
                d=ds[-1];ctx=replace(d.context,atr20_before=None,atr20_verified=None,midpoint_structure_proven=None)
                o=evaluate_pa_adapter(ff,a,s.snapshot_id,s.signal_idx,s.direction,ctx,h,as_of=d.known_at,
                    pattern_name=s.rule,synthetic_fixture=True,quote_archive=d.quote_archive,timed_cost=d.timed_cost)
                self.assertEqual(o['result']['PA_plus_checks']['e'],'TRUE')
                self.assertEqual(o['result']['PA_plus_checks']['f'],expected)
                got=parent_observations(b,{'E1':r},o,ff['D1'],s,synthetic_fixture=True)
                self.assertEqual(got['PA_plus_e'],'TRUE',got)
                self.assertEqual(got['PA_plus'],expected,got)
                self.assertEqual(got['PA_plus_confirmation_at'],o['result']['evidence']['PA_plus_e_confirmation_time'])
                self.assertEqual(got['canonical_pa_signal_event_id'],b['canonical_pa_signal_event_id'])
                self.assertEqual(got['new_event_ids'],[])
                self.assertIsNone(got['formal_eligible'])
                self.assertTrue(all(x['state']=='UNKNOWN' for x in got['E8'].values()))
                self.assertEqual(parent_observations(b,{'E1':r},o,ff['D1'],s)['PA_plus'],'UNKNOWN')
                self.assertEqual(parent_observations(b,{},o,ff['D1'],s,synthetic_fixture=True)['PA_plus'],'UNKNOWN')

    def test_verified_original_signal_negative_distinct_from_unproved(self):
        f,a,h,c,s=fixture()
        f['D1'].loc[f['D1'].index[-1],['open','high','low','close']]=[100.1,100.3,100.,100.2]
        d=historical_prefix_digests(f,s.cutoff)
        h=replace(h,signal_prefix_digests=d);s=replace(s,signal_prefix_digests=d)
        n=birth_pa_paths(f,a,s,c,h,synthetic_fixture=True)
        self.assertEqual(n['status'],'TECHNICAL_NEGATIVE_SLOT_RECOMPUTED',n)
        self.assertEqual(n['signal_state'],'FALSE');self.assertEqual(n['births'],[])
        self.assertIsNone(n['canonical_pa_signal_event_id']);self.assertIsNone(n['formal_eligible'])
        self.assertEqual(birth_pa_paths(f,a,s,c,h,known_at=s.cutoff)['status'],'NOT_RUN')

    def test_original_oco_first_typed_sibling_cancels_without_new_event(self):
        f,a,h,c,s=fixture();h=replace(h,obstacles=(replace(h.obstacles[0],lower=102.6,upper=102.8),))
        sig=f['D1'].index[-1];ff=append(f,[100.3,100.4,99.8,100.0]);end=ff['D1'].index[-1]
        ref=sig+pd.Timedelta(minutes=2)
        qp=pd.DataFrame({'bid':[99.88,99.88],'ask':[99.90,99.90]},index=[ref,end])
        qa=QuoteArchiveInput(qp,'G04','D1','synthetic_source','SYNTHETIC',sig,end,end,True,True)
        tc=TimedCostInput(c.cost_basis,sig,end,end)
        qc=replace(c,quote=replace(c.quote,buy=99.90,sell=99.88,observed_at=end),
            path_references={'E5':EntryEvidence(99.90,ref,'synthetic_source',True,True)},
            atr20_before=None,atr20_verified=None,analysis_cutoff=end)
        st=step(ff,quote_context=qc,quote_archive=qa,timed_cost=tc)
        b=birth_pa_paths(f,a,s,c,h,synthetic_fixture=True)
        rs={x:replay_pa_closes(f,a,s,c,h,(st,),path_id=x,synthetic_fixture=True) for x in ('E2','E5')}
        self.assertEqual(rs['E2']['event']['status'],'WAIT_ENTRY')
        self.assertEqual(rs['E5']['event']['status'],'ELIGIBLE')
        o=evaluate_pa_adapter(ff,a,s.snapshot_id,s.signal_idx,s.direction,qc,h,as_of=end,pattern_name=s.rule,
            synthetic_fixture=True,quote_archive=qa,timed_cost=tc)
        got=parent_observations(b,rs,o,ff['D1'],s,synthetic_fixture=True)
        self.assertEqual(got['E8']['E8_E5']['state'],'OCO_OBSERVATION',got)
        self.assertEqual(got['E8']['E8_E5']['reason'],'E5_FIRST_CANCEL_OTHER')
        self.assertEqual(got['new_event_ids'],[]);self.assertIsNone(got['formal_eligible'])
        self.assertEqual(parent_observations(b,{'E5':rs['E5']},o,ff['D1'],s,synthetic_fixture=True)['E8']['E8_E5']['state'],'UNKNOWN')
