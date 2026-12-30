import unittest
from dataclasses import replace
import pandas as pd
from tests.test_g_verified_live_quote_path_1415 import case
from tests.test_production_g import mirror
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput
from src.production.integration.gb_confirmed_quote_v2 import rehearse_gb_clean_confirmed_window,verify_actual_gb_clean_confirmed_window

def requests(path):
    req,e=case(path);short=path=='G4';ref=req.quote.quote.reference_price
    clean=(ref,ref+.02) if short else (ref-.02,ref);out=[];times=[req.quote.reference_at]
    for n in range(1,7):
        b=req.frame.bars.copy()
        for j in range(n):
            neutral=[102.6+j*.1,103+j*.1,102.4+j*.1,102.8+j*.1]
            if short:neutral=mirror([neutral])[0]
            b.loc[b.index[-1]+pd.Timedelta(days=1)]=neutral+[1]
        last=b.index[-1];cut=last+pd.Timedelta(hours=2);cur=cut-pd.Timedelta(minutes=1);q=req.quote
        times.append(cur)
        tape=pd.DataFrame([clean]*len(times),columns=['bid','ask'],index=times)
        ar=QuoteArchiveInput(tape,'G11','D1',q.quote.quote_source,'SYNTHETIC',b.index[e.confirmation_idx],cut,cut,True,True)
        cost=TimedCostInput(q.quote.cost_basis,q.cost_effective_at,cut,cut)
        qq=replace(q.quote,current_idx=len(b))
        q=replace(q,quote=qq,current_at=cur,verified_at=cut,cost_verified_at=cut,cost_valid_through=cut,
                  quote_archive=ar,timed_cost=cost,reference_bid=clean[0],reference_ask=clean[1],current_bid=clean[0],current_ask=clean[1])
        out.append(replace(req,frame=replace(req.frame,bars=b,approved_as_of=cut),quote=q,cutoff=cut))
    return tuple(out)

class TestGBConfirmedQuote(unittest.TestCase):
    def test_g3_g4_clean_sixth_expiry(self):
        for path in ('G3','G4'):
            r=rehearse_gb_clean_confirmed_window(requests(path))
            self.assertEqual(r['status'],'SYNTHETIC_CLEAN_GB_WINDOW',r)
            self.assertEqual(r['confirmed_age'],6);self.assertEqual(r['wait_retest_age'],1)
            self.assertEqual([x['original_status'] for x in r['closed_bar_receipts']],['ELIGIBLE']*5+['EXPIRED'])
            self.assertFalse(r['actual_source_verified']);self.assertIsNone(r['formal_trade_eligible']);self.assertIsNone(r['actual_fill'])
    def test_missing_quote_omission_and_actual_reject(self):
        r=requests('G3');one,two=r[:2]
        for altered in (replace(one,quote=replace(one.quote,timed_cost=None)),
                        replace(one,quote=replace(one.quote,quote=replace(one.quote.quote,reference_idx=one.quote.quote.reference_idx+1)))):
            self.assertEqual(rehearse_gb_clean_confirmed_window((altered,))['status'],'UNKNOWN')
        bad=replace(two,quote=replace(two.quote,quote_archive=replace(two.quote.quote_archive,quotes=two.quote.quote_archive.quotes.iloc[[0,2]])))
        self.assertEqual(rehearse_gb_clean_confirmed_window((one,bad))['status'],'UNKNOWN')
        self.assertEqual(verify_actual_gb_clean_confirmed_window(None,{}, {},prepared_requests=(one,),latest_decision_at=one.cutoff)['status'],'UNKNOWN')
    def test_future_quote_and_same_bar_ambiguity(self):
        one=requests('G3')[0]
        future=replace(one,quote=replace(one.quote,current_at=one.cutoff+pd.Timedelta(minutes=1)))
        self.assertEqual(rehearse_gb_clean_confirmed_window((future,))['status'],'UNKNOWN')
        # Both frozen barriers on the same completed post-confirmation bar.
        b=one.frame.bars.copy();b.loc[b.index[-1],'high']=112.;b.loc[b.index[-1],'low']=98.
        ambiguous=replace(one,frame=replace(one.frame,bars=b))
        r=rehearse_gb_clean_confirmed_window((ambiguous,))
        self.assertEqual(r['reason'],'GB_CONFIRMED_TECHNICAL_PROJECTION_NOT_CLEAN')
        self.assertIsNone(r['actual_fill']);self.assertIsNone(r['formal_trade_eligible'])
