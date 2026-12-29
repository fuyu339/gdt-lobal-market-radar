"""Typed completed-bar history may not hide divergent executable quotes."""
from copy import deepcopy
from dataclasses import replace
from unittest import TestCase
import pandas as pd
from tests import test_pa_typed_execution_clock as prior
from tests.test_pa_formal_clock_consumer_binding import seal
from src.production.integration.formal_rr_join import verify_join_for_plan
from src.production.decisions import assess_plan

class PACompletedQuoteHistory(TestCase):
    def test_completed_bar_conflicting_stop_target_and_side_unknown(self):
        t=prior.PATypedExecutionClock();orig=t.fixture(100.45)
        frames,a,h,c,i,_,archive,cost=orig
        # Separate OHLC and independently admitted typed quote source; the
        # new completed bar has neither boundary in its recorded OHLC.
        sig=frames['D1'].index[i];barclose=sig+pd.Timedelta(days=1)
        cut=barclose+pd.Timedelta(minutes=10)
        f=frames['D1'];row=f.iloc[[-1]].copy();row.index=pd.DatetimeIndex([barclose])
        row[['open','high','low','close']]=[100.4,100.6,100.3,100.45]
        row['bar_start']=sig;row['bar_end']=row['published_at']=barclose
        frames={**frames,'D1':pd.concat([f,row])}
        c=replace(c,analysis_cutoff=cut,quote=replace(c.quote,observed_at=cut))
        cost=replace(cost,valid_through=cut,verified_at=cut)
        base=pd.concat([archive.quotes.iloc[[0]],pd.DataFrame([(100.43,100.45)],columns=['bid','ask'],index=[cut])])
        qa=replace(archive,quotes=base,known_through=cut,verified_at=cut)
        out=t.run_typed((frames,a,h,c,i,cut,qa,cost))
        p=next(p for p in out['result']['paths']if p['path_id']=='E1')
        self.assertEqual(p['status'],'CURRENT')
        self.assertAlmostEqual(out['formal_path_rr_evidence']['E1']['synthetic_net_RR'],2.280254777070064)
        for name,pair in [('stop',(round(p['stop']-.03,2),round(p['stop']-.01,2))),
                          ('target',(round(p['target']+.01,2),round(p['target']+.03,2))),
                          ('spread_straddle',(round(p['stop']-.01,2),round(p['stop']+.01,2)))]:
            with self.subTest(boundary=name):
                q=pd.concat([base,pd.DataFrame([pair],columns=['bid','ask'],index=[sig+pd.Timedelta(hours=2)])]).sort_index()
                got=t.run_typed((frames,a,h,c,i,cut,replace(qa,quotes=q),cost))
                path=next(x for x in got['result']['paths'] if x['path_id']=='E1')
                self.assertEqual((path['status'],path['reason']),('PATH_UNKNOWN','TYPED_COMPLETED_QUOTE_HISTORY_CONFLICT'))
                self.assertIsNone(path['rr_net'])
                rr=got['formal_path_rr_evidence']['E1']
                self.assertEqual(rr['synthetic_classification'],'UNKNOWN')
                self.assertIsNone(rr['synthetic_net_RR'])
                plan=next(z for z in got['observed_plans']if z['path_id']=='E1')
                self.assertIsNot(assess_plan(a,plan,allow_synthetic=True)['eligible'],True)
                self.assertEqual(path['life'][-1]['interpretation'],'TYPED_FULL_QUOTE_HISTORY_NOT_FILL')
                print('PA_COMPLETED_TYPED_QUOTE_CONFLICT',name,path['status'],rr['synthetic_classification'])

    def test_mirrored_short_and_completed_bar_precedence(self):
        from tests.test_pa_verified_live_quote_path_1345 import PALiveQuotePathTests
        from src.production.integration.pa_adapter import evaluate_pa_adapter
        from src.production.integration.automatic_strategy import TimedCostInput
        frames,a,h,c,i,_,when,bid,ask,archive,_,path=PALiveQuotePathTests().case('short')
        f=frames['D1'];sig=f.index[i];barclose=sig+pd.Timedelta(days=1);cut=barclose+pd.Timedelta(minutes=10)
        row=f.iloc[[-1]].copy();row.index=pd.DatetimeIndex([barclose])
        row[['open','high','low','close']]=[99.6,99.7,99.4,99.55]
        row['bar_start']=sig;row['bar_end']=row['published_at']=barclose
        c=replace(c,analysis_cutoff=cut,quote=replace(c.quote,observed_at=cut))
        cost=TimedCostInput(c.cost_basis,sig,cut,cut)
        quote=replace(archive,quotes=pd.DataFrame([(bid,ask),(round(path['stop']+.01,2),round(path['stop']+.03,2)),(bid,ask)],
            columns=['bid','ask'],index=[when,sig+pd.Timedelta(hours=2),cut]),known_through=cut,verified_at=cut)
        def evaluate(bar):
            fs={**frames,'D1':pd.concat([f,bar])}
            return evaluate_pa_adapter(fs,a,a['snapshot_id'],i,'short',c,h,as_of=cut,synthetic_fixture=True,
                quote_archive=quote,timed_cost=cost)
        got=evaluate(row)
        p=next(x for x in got['result']['paths'] if x['path_id']=='E1')
        self.assertEqual(p['status'],'PATH_UNKNOWN')
        self.assertEqual(p['reason'],'TYPED_COMPLETED_QUOTE_HISTORY_CONFLICT')
        self.assertIsNone(got['formal_path_rr_evidence']['E1']['synthetic_net_RR'])
        # Already-proven completed-bar terminal is not revived or overwritten
        # by subsequent quote evidence irrespective of which one happened first.
        hit=row.copy();hit['high']=path['stop']+.1
        p=next(x for x in evaluate(hit)['result']['paths'] if x['path_id']=='E1')
        self.assertEqual(p['reason'],'ENTRY_AND_BOUNDARY_SAME_BAR')
        self.assertIsNone(p['rr_net'])

    def test_positive_clock_must_bind_full_history_digest(self):
        t=prior.PATypedExecutionClock();fixture=t.fixture(100.45);out=t.run_typed(fixture)
        p=next(x for x in out['observed_plans']if x['path_id']=='E1')
        self.assertTrue(verify_join_for_plan(p,allow_synthetic=True)['gate'])
        rec=p['pa_execution_clock_evidence'];self.assertEqual(rec['schema'],'GDT_PA_TYPED_EXECUTION_CLOCK_V6')
        self.assertEqual(rec['typed_full_quote_path_sha256'],p['adapter_source_binding']['typed_full_quote_history_receipt']['evidence_sha256'])
        for mode in ('remove','substitute'):
            q=deepcopy(p)
            if mode=='remove':q['adapter_source_binding'].pop('typed_full_quote_history_receipt')
            else:q['adapter_source_binding']['typed_full_quote_history_receipt']['evidence_sha256']='a'*64
            q['execution_binding']['source']=q['adapter_source_binding']
            rr=q['formal_path_rr_evidence'];rr['execution_binding_sha256']=seal(q['execution_binding'])
            rr['receipt_sha256']=seal({k:v for k,v in rr.items()if k!='receipt_sha256'})
            self.assertIsNone(verify_join_for_plan(q,allow_synthetic=True)['gate'])
