"""Original typed G adapter -> original clean six closed-bar lifecycle."""
import unittest
from dataclasses import replace
import pandas as pd
from tests.test_historical_lifecycle_v2_gr import case as birth_case
from tests.test_g_verified_live_quote_path_1415 import case
from tests.test_production_g import mirror
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput
from src.production.integration.historical_lifecycle_v2 import rehearse_g_reversal,rehearse_gr_clean_confirmed_window

def inputs(path):
    slot,b,z,obs=birth_case(path)
    first=rehearse_g_reversal(slot,b,z,obs,symbol='XAU/USD',tick_size=.01,first_transition=True)
    req,e=case(path);short=path=='G2';reference=req.quote.quote.reference_price;clean=(reference,reference+.02) if short else (reference-.02,reference)
    requests=[];quote_times=[req.quote.reference_at]
    for n in range(1,7):
        b=req.frame.bars.copy()
        for j in range(n):
            neutral=[102.6+j*.1,103+j*.1,102.4+j*.1,102.8+j*.1]
            if short:neutral=mirror([neutral])[0]
            b.loc[b.index[-1]+pd.Timedelta(days=1)]=neutral+[1]
        last=b.index[-1];cut=last+pd.Timedelta(hours=2);cur=cut-pd.Timedelta(minutes=1);q=req.quote
        # Exact same first available quote; verified current quotes through each
        # historical decision, no terminal boundary touched in this fixture.
        quote_times.append(cur)
        quotes=pd.DataFrame([clean]*len(quote_times),columns=['bid','ask'],index=quote_times)
        archive=QuoteArchiveInput(quotes,'G11','D1',q.quote.quote_source,'SYNTHETIC',b.index[e.confirmation_idx],cut,cut,True,True)
        cost=TimedCostInput(q.quote.cost_basis,q.cost_effective_at,cut,cut)
        qq=replace(q.quote,current_idx=len(b))
        q=replace(q,quote=qq,current_at=cur,verified_at=cut,cost_verified_at=cut,cost_valid_through=cut,
                  quote_archive=archive,timed_cost=cost,reference_bid=clean[0],reference_ask=clean[1],current_bid=clean[0],current_ask=clean[1])
        requests.append(replace(req,frame=replace(req.frame,bars=b,approved_as_of=cut),quote=q,cutoff=cut))
    return replace(slot,snapshot_id=req.frame.snapshot_id),first['event'],e.confirmation_idx,tuple(requests)

class TestGRConfirmedWindow(unittest.TestCase):
    def test_verified_synthetic_quotes_clean_sixth_expiry(self):
        for path in ('G1','G2'):
            s,event,ci,req=inputs(path)
            r=rehearse_gr_clean_confirmed_window(s,event,ci,req)
            self.assertEqual(r['status'],'CONFIRMED_CLEAN_WINDOW_REHEARSED',r)
            self.assertEqual(r['event']['status'],'EXPIRED')
            self.assertEqual(r['event']['confirmed_age'],6)
            self.assertEqual([v['event']['confirmed_age'] for v in r['closed_bar_receipts']],list(range(1,7)))
            self.assertTrue(all(v['actual_fill'] is None and v['actual_source_verified'] is False for v in r['closed_bar_receipts']))
            self.assertIsNone(r['formal_trade_eligible']);self.assertFalse(r['live_inventory_ready'])
        print('TYPED_SYNTHETIC_QUOTES_AND_ORIGINAL_CLEAN_SIXTH_EXPIRY_NO_ACTUAL_AUTHORITY')

    def test_later_quote_history_omission_cannot_rewrite_prior_closed_tracking(self):
        s,event,ci,req=inputs('G1');two=req[1]
        archive=two.quote.quote_archive
        bad=replace(two,quote=replace(two.quote,quote_archive=replace(archive,quotes=archive.quotes.iloc[[0,2]])))
        result=rehearse_gr_clean_confirmed_window(s,event,ci,(req[0],bad))
        self.assertEqual(result['status'],'UNKNOWN')
        self.assertEqual(result['reason'],'G_REVERSE_CONFIRMED_HISTORICAL_QUOTE_PREFIX_CHANGED')
        self.assertIsNone(result['actual_fill'])
        print('LATER_QUOTE_PREFIX_OMISSION_REJECTED')

    def test_missing_typed_quote_or_wrong_reference_bucket_stays_unknown(self):
        s,event,ci,req=inputs('G1');one=req[0]
        for modified in (replace(one,quote=replace(one.quote,timed_cost=None)),
                         replace(one,quote=replace(one.quote,quote=replace(one.quote.quote,reference_idx=ci+2)))):
            r=rehearse_gr_clean_confirmed_window(s,event,ci,(modified,))
            self.assertEqual(r['status'],'UNKNOWN');self.assertIsNone(r['event']);self.assertIsNone(r['actual_fill'])
        print('MISSING_TYPED_ARCHIVE_OR_WRONG_REFERENCE_BUCKET_CANNOT_TRACK')
