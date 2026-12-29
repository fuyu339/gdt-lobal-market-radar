"""Typed G paths cannot ignore a complete executable quote history."""
from copy import deepcopy
from dataclasses import replace
import pandas as pd
from unittest import TestCase
from tests.test_g_verified_live_quote_path_1415 import case
from tests.test_g_typed_archive_lifecycle_binding import seal
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput
from src.production.integration.g_adapter import run_g_adapter,decision_plan_from_g_event
from src.production.integration.formal_rr_join import verify_join_for_plan

class GCompletedQuoteHistory(TestCase):
    def test_four_paths_completed_bar_quote_conflict(self):
        for path in ('G1','G2','G3','G4'):
            req,e=case(path);short=req.quote.side=='bid';r=req.quote.quote.reference_price
            b=req.frame.bars.copy();old=b.index[-1];stamp=old+pd.Timedelta(days=1)
            cut=stamp+pd.Timedelta(hours=2);cur=cut-pd.Timedelta(minutes=1)
            b.loc[stamp]=[r,r+.1,r-.1,r,1];q=req.quote;qq=replace(q.quote,current_idx=len(b))
            q=replace(q,quote=qq,current_at=cur,verified_at=cut,cost_verified_at=cut,cost_valid_through=cut)
            clean=(r,r+.02)if short else(r-.02,r)
            stop=tuple(round(v,2)for v in ((e.stop+.01,e.stop+.03)if short else(e.stop-.03,e.stop-.01)))
            target=tuple(round(v,2)for v in ((e.target-.03,e.target-.01)if short else(e.target+.01,e.target+.03)))
            straddle=(round(e.stop-.01,2),round(e.stop+.01,2))
            for kind,pair in [('CLEAN',None),('STOP',stop),('TARGET',target),('STRADDLE',straddle)]:
                with self.subTest(path=path,kind=kind):
                    rows=[clean,clean] if pair is None else [clean,pair,clean]
                    labels=[q.reference_at,cur] if pair is None else [q.reference_at,old+pd.Timedelta(hours=2),cur]
                    df=pd.DataFrame(rows,columns=['bid','ask'],index=labels)
                    archive=QuoteArchiveInput(df,'G11','D1',qq.quote_source,'SYNTHETIC',old,cut,cut,True,True)
                    tc=TimedCostInput(qq.cost_basis,q.cost_effective_at,q.cost_valid_through,q.cost_verified_at)
                    bound=replace(q,quote_archive=archive,timed_cost=tc,live_confirmation_known_at=old,
                                  reference_bid=clean[0],reference_ask=clean[1],current_bid=clean[0],current_ask=clean[1])
                    res=run_g_adapter(replace(req,frame=replace(req.frame,bars=b,approved_as_of=cut),quote=bound,cutoff=cut))
                    self.assertEqual(res.status,'COMPLETE',res.reject_reasons);v=res.events[path]
                    rr=res.evidence['formal_path_rr_evidence']
                    if pair is None:
                        self.assertTrue(res.eligible)
                        self.assertAlmostEqual(rr['synthetic_net_RR'],e.rr_net)
                        plan=decision_plan_from_g_event(v,evidence=res.evidence)
                        rec=plan['g_execution_clock_evidence']
                        self.assertEqual(rec['schema'],'GDT_G_EXECUTION_CLOCK_V6')
                        self.assertTrue(verify_join_for_plan(plan,allow_synthetic=True)['gate'])
                        self.assertEqual(rec['typed_full_quote_path_sha256'],plan['adapter_source_binding']['typed_full_quote_history_receipt']['evidence_sha256'])
                        tamper=deepcopy(plan);tamper['adapter_source_binding'].pop('typed_full_quote_history_receipt')
                        tamper['execution_binding']['source']=tamper['adapter_source_binding']
                        j=tamper['formal_path_rr_evidence'];j['execution_binding_sha256']=seal(tamper['execution_binding'])
                        j['receipt_sha256']=seal({k:x for k,x in j.items()if k!='receipt_sha256'})
                        self.assertIsNone(verify_join_for_plan(tamper,allow_synthetic=True)['gate'])
                    else:
                        self.assertIsNot(res.eligible,True)
                        self.assertEqual(v.status,'UNKNOWN');self.assertIsNone(v.rr_net)
                        self.assertEqual(v.transitions[-1]['reason'],'TYPED_COMPLETED_QUOTE_HISTORY_CONFLICT')
                        self.assertEqual(rr['synthetic_classification'],'UNKNOWN')
                        self.assertIsNone(rr['synthetic_net_RR'])
                    print('G_COMPLETED_TYPED_QUOTE',path,kind,v.status,rr['synthetic_classification'],rr['synthetic_net_RR'])
