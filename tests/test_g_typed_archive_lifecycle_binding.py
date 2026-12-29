"""Complete typed archive governs all original G directions, synthetic only."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
import unittest
import pandas as pd
from tests.test_g_verified_live_quote_path_1415 import case
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput,_pa_live_quote_suffix
from src.production.integration.g_adapter import run_g_adapter,decision_plan_from_g_event
from src.production.integration.formal_rr_join import verify_join_for_plan

def typed(req,rows,*,caller_tape=None):
    b=req.frame.bars;last=b.index[-1];r=req.quote.reference_at;c=req.quote.current_at;cut=req.cutoff
    times=[r]+[r+pd.Timedelta(minutes=n+1) for n in range(len(rows)-2)]+[c]
    df=pd.DataFrame(rows,columns=['bid','ask'],index=times)
    archive=QuoteArchiveInput(df,req.frame.instrument_id,req.frame.timeframe,req.quote.quote.quote_source,
                              'SYNTHETIC',last,cut,cut,True,True)
    q=req.quote
    cost=TimedCostInput(q.quote.cost_basis,q.cost_effective_at,q.cost_valid_through,q.cost_verified_at)
    bound=replace(q,quote_archive=archive,timed_cost=cost,live_quote_path=caller_tape,
                  live_confirmation_known_at=last,reference_bid=float(df.bid.iloc[0]),reference_ask=float(df.ask.iloc[0]),
                  current_bid=float(df.bid.iloc[-1]),current_ask=float(df.ask.iloc[-1]))
    return replace(req,quote=bound),_pa_live_quote_suffix(df,archive,last,last,cut)

def seal(v):
    return sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False,default=str).encode()).hexdigest()

class GTypedArchiveLifecycle(unittest.TestCase):
    def test_all_four_typed_paths_preserve_terminal_archive_not_clean_caller(self):
        for path in ('G1','G2','G3','G4'):
            req,event=case(path);short=req.quote.side=='bid';r=req.quote.quote.reference_price
            clean=(r,r+.02)if short else(r-.02,r)
            base,fake=typed(req,[clean,clean])
            observed=run_g_adapter(base)
            self.assertEqual(observed.status,'COMPLETE',observed.reject_reasons)
            self.assertTrue(observed.eligible)
            e=observed.events[path]
            self.assertEqual((e.rr_net,e.score),(event.rr_net,event.score))
            plan=decision_plan_from_g_event(e,evidence=observed.evidence)
            self.assertEqual(plan['g_execution_clock_evidence']['schema'],'GDT_G_EXECUTION_CLOCK_V6')
            self.assertEqual(plan['adapter_source_binding']['selected_geometry_sha256'],plan['g_execution_clock_evidence']['selected_geometry_sha256'])
            self.assertTrue(verify_join_for_plan(plan,allow_synthetic=True)['gate'])
            stop=event.stop;target=event.target
            hitstop=tuple(round(v,2)for v in ((stop+.01,stop+.03)if short else(stop-.03,stop-.01)))
            hittarget=tuple(round(v,2)for v in ((target-.03,target-.01)if short else(target+.01,target+.03)))
            for hit,expected,reason in ((hitstop,'INVALID','VERIFIED_LIVE_QUOTE_PROTECTION_TOUCHED'),
                                       (hittarget,'COMPLETED','VERIFIED_LIVE_QUOTE_FIRST_TARGET_TOUCHED')):
                for caller in (None,fake):
                    with self.subTest(path=path,expected=expected,caller=caller is not None):
                        bound,tape=typed(req,[clean,hit,clean],caller_tape=caller)
                        result=run_g_adapter(bound)
                        self.assertEqual(result.status,'COMPLETE',result.reject_reasons)
                        e=result.events[path]
                        self.assertEqual(e.status,expected,e.transitions)
                        self.assertIsNone(e.rr_net)
                        self.assertIsNot(result.eligible,True)
                        self.assertEqual(e.transitions[-1]['reason'],reason)
                        self.assertEqual(e.transitions[-1]['quote_path_sha256'],tape.evidence_sha256)
                        self.assertEqual(result.evidence['formal_path_rr_evidence']['synthetic_classification'],'UNKNOWN')

    def test_tape_and_typed_source_parity_rechecked_after_reseal(self):
        req,_=case('G1');r=req.quote.quote.reference_price
        bound,tape=typed(req,[(r-.02,r),(r-.02,r)])
        r=run_g_adapter(bound);self.assertTrue(r.eligible)
        p=decision_plan_from_g_event(r.events['G1'],evidence=r.evidence)
        self.assertEqual(p['g_execution_clock_evidence']['live_quote_path_sha256'],tape.evidence_sha256)
        self.assertTrue(verify_join_for_plan(p,allow_synthetic=True)['gate'])
        self.assertIsNone(verify_join_for_plan(p)['gate'])
        q=deepcopy(p)
        q['adapter_source_binding']['live_quote_path_receipt']['evidence_sha256']='a'*64
        q['execution_binding']['source']=q['adapter_source_binding']
        j=q['formal_path_rr_evidence'];j['execution_binding_sha256']=seal(q['execution_binding']);j['receipt_sha256']=seal({k:v for k,v in j.items()if k!='receipt_sha256'})
        self.assertIsNone(verify_join_for_plan(q,allow_synthetic=True)['gate'])

    def test_missing_or_disagreeing_typed_archive_blocks(self):
        req,_=case('G1');r=req.quote.quote.reference_price
        bound,_=typed(req,[(r-.02,r),(r-.02,r)])
        for changes in ({'timed_cost':None},{'quote_archive':replace(bound.quote.quote_archive,complete_verified=False)},
                        {'quote_archive':replace(bound.quote.quote_archive,source='different')},
                        {'timed_cost':replace(bound.quote.timed_cost,verified_at=bound.cutoff-pd.Timedelta(minutes=1))}):
            got=run_g_adapter(replace(bound,quote=replace(bound.quote,**changes)))
            self.assertEqual(got.status,'BLOCKED',got.reject_reasons)
            self.assertEqual(got.evidence['formal_path_rr_evidence']['synthetic_classification'],'UNKNOWN')

if __name__=='__main__':unittest.main()
