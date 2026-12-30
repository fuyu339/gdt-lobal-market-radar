"""Original E1 first-quote and six-close synthetic technical bridge tests."""
from dataclasses import replace
from unittest import TestCase
import pandas as pd
from tests.test_pa_historical_lifecycle_bridge import fixture,append,step
from src.production.integration.pa_historical_lifecycle import birth_pa_paths
from src.production.integration.pa_e1_lifecycle import PAE1Decision,replay_pa_e1
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput
from src.production.pa import EntryEvidence
from src.production.lifecycle import make_event,DEFAULT_TTL


def quote_decision(f,c,sig,k,quotes,ref_at=None,calendar=None):
    ref_at=quotes.index[0] if ref_at is None else ref_at
    q=QuoteArchiveInput(quotes,'G04','D1','synthetic_source','SYNTHETIC',sig,k,k,True,True)
    cost=TimedCostInput(c.cost_basis,sig,k,k)
    cur=quotes.iloc[-1]
    ctx=replace(c,quote=replace(c.quote,buy=float(cur.ask),sell=float(cur.bid),observed_at=quotes.index[-1]),
        path_references={'E1':EntryEvidence(float(quotes.loc[ref_at,'ask']),ref_at,q.source,True,True)},analysis_cutoff=k)
    return PAE1Decision(f,k,ctx,q,cost,calendar)


class PaE1Bridge(TestCase):
    def setup(self):
        f,a,h,c,s=fixture();sig=f['D1'].index[-1];k=sig+pd.Timedelta(minutes=10)
        quotes=pd.DataFrame({'bid':[100.43,100.43],'ask':[100.45,100.45]},
              index=[sig+pd.Timedelta(minutes=2),k])
        return f,a,h,c,s,sig,k,quotes

    def replay(self,f,a,h,c,s,decisions):
        return replay_pa_e1(f,a,s,c,h,tuple(decisions),synthetic_fixture=True)

    def test_signal_birth_has_no_future_quote_then_exact_first_quote(self):
        f,a,h,c,s,sig,k,quotes=self.setup()
        birth=birth_pa_paths(f,a,s,c,h,synthetic_fixture=True)
        pending=birth['pending_e1'];self.assertIsNone(pending['entry'])
        self.assertEqual(pending['entry_rule'],'NEXT_AVAILABLE_ACTUAL_QUOTE_AFTER_SIGNAL')
        self.assertNotIn('PA_E1',[e['strategy'] for e in birth['births']])
        no=self.replay(f,a,h,c,s,[])
        self.assertEqual(no['reason'],'E1_NEXT_ACTUAL_QUOTE_NOT_OBSERVED')
        self.assertNotIn('canonical_e1_child_id',no)
        d=quote_decision(f,c,sig,k,quotes)
        yes=self.replay(f,a,h,c,s,[d])
        self.assertEqual(yes['status'],'PARTIAL_E1_OBSERVATION_RECOMPUTED',yes)
        self.assertEqual(yes['technical_state'],'CURRENT')
        self.assertEqual(yes['first_reference']['price'],100.45)
        self.assertEqual(yes['first_reference']['observed_at'],quotes.index[0].isoformat())
        self.assertEqual(yes['first_reference']['known_at'],k.isoformat())
        self.assertEqual(yes['canonical_pa_signal_event_id'],pending['canonical_pa_signal_event_id'])
        child=make_event(instrument=s.instrument_id,timeframe=s.timeframe,zone_id=s.zone_id,strategy='PA_E1',direction=s.direction,
            signal_time=s.cutoff,frozen={},ttl=DEFAULT_TTL['CONFIRMED'],status='SIGNAL')
        self.assertEqual(yes['canonical_e1_child_id'],child['event_id'])
        self.assertIsNone(yes['formal_eligible']);self.assertIsNone(yes['formal_net_RR']);self.assertIsNone(yes['actual_fill'])
        self.assertFalse(yes['observed_quote_clock_verified'])
        actual=replay_pa_e1(f,a,s,c,h,(d,),known_at=s.cutoff)
        self.assertEqual(actual['reason'],'E1_ORIGINAL_SIGNAL_FROZEN_GEOMETRY_UNPROVED')

    def test_later_reference_or_revisions_cannot_replace_first_quote(self):
        f,a,h,c,s,sig,k,quotes=self.setup()
        late=quote_decision(f,c,sig,k,quotes,ref_at=quotes.index[-1])
        no=self.replay(f,a,h,c,s,[late])
        self.assertEqual(no['reason'],'E1_FIRST_TYPED_QUOTE_OR_SESSION_UNPROVED')
        one=quote_decision(f,c,sig,k,quotes)
        second_k=k+pd.Timedelta(minutes=1)
        edited=quotes.copy();edited.iloc[0]=[100.44,100.46]
        edited.loc[second_k]=[100.44,100.46]
        second=quote_decision(f,c,sig,second_k,edited)
        no=self.replay(f,a,h,c,s,[one,second])
        self.assertEqual(no['reason'],'E1_ORIGINAL_FIRST_QUOTE_OR_PREFIX_REVISED')
        self.assertEqual(len(no['observations']),1)

    def test_original_sixth_complete_bar_target_before_expiry_and_no_seventh(self):
        f,a,h,c,s,sig,k,q=self.setup()
        one=quote_decision(f,c,sig,k,q)
        for target_on_sixth,wanted in ((False,'EXPIRED'),(True,'COMPLETED')):
            with self.subTest(target_on_sixth=target_on_sixth):
                ff=f;qq=q.copy();ds=[one]
                for i in range(1,8):
                    ff=append(ff,[100.6,103.4 if i==6 and target_on_sixth or i==7 else 101.,100.4,100.7])
                    end=ff['D1'].index[-1];qq=qq.copy();qq.loc[end]=[100.43,100.45]
                    ds.append(quote_decision(ff,c,sig,end,qq,calendar=step(ff).calendar))
                got=self.replay(f,a,h,c,s,ds)
                self.assertEqual((got['technical_state'],got['observations'][-1]['signal_age_completed_bars']),(wanted,6),got)
                self.assertEqual(got['observations'][-1]['history_freshness'],1)
                self.assertTrue(got['original_sixth_bar_processed'])
                self.assertEqual(len(got['observations']),7)
                self.assertIsNone(got['formal_eligible'])

    def test_first_bar_ambiguous_boundary_censors_and_no_later_recovery(self):
        f,a,h,c,s,sig,k,q=self.setup()
        one=quote_decision(f,c,sig,k,q)
        ff=append(f,[100.4,104.,98.,100.6]);end=ff['D1'].index[-1]
        qq=q.copy();qq.loc[end]=[100.43,100.45]
        two=quote_decision(ff,c,sig,end,qq,calendar=step(ff).calendar)
        got=self.replay(f,a,h,c,s,[one,two])
        self.assertEqual(got['technical_state'],'PATH_UNKNOWN')
        self.assertTrue(got['terminal_or_censored'])
        self.assertIsNone(got['actual_fill'])

    def test_first_quote_at_original_boundary_does_not_reselect_target_or_protection(self):
        f,a,h,c,s,sig,k,_=self.setup()
        pending=birth_pa_paths(f,a,s,c,h,synthetic_fixture=True)['pending_e1']
        for price,status in ((103.30,'MISSED'),(98.90,'INVALID')):
            with self.subTest(status=status):
                q=pd.DataFrame({'bid':[price-.02,price-.02],'ask':[price,price]},
                     index=[sig+pd.Timedelta(minutes=2),k])
                got=self.replay(f,a,h,c,s,[quote_decision(f,c,sig,k,q)])
                self.assertEqual(got['technical_state'],status,got)
                self.assertEqual(got['frozen_e1_geometry'],pending)
                self.assertTrue(got['terminal_or_censored'])
                self.assertIsNone(got['formal_net_RR'])
                self.assertIsNone(got['actual_fill'])
