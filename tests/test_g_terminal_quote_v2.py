"""Actual original adapters exercised with synthetic exact terminal quote tapes."""
from dataclasses import replace
import unittest
import pandas as pd
from tests.test_historical_lifecycle_v2_gr_confirmed import inputs
from tests.test_gb_confirmed_quote_v2 import requests
from src.production.integration.historical_lifecycle_v2 import rehearse_gr_clean_confirmed_window
from src.production.integration.gb_confirmed_quote_v2 import rehearse_gb_clean_confirmed_window
from src.production.integration.g_adapter import run_g_adapter

def terminal(one,two,kind,*,quote=True,both=False,late=False):
    e=run_g_adapter(one).events[one.path]
    b=two.frame.bars.copy();q=two.quote;archive=q.quote_archive
    if kind=='COMPLETED':
        b.loc[b.index[-1],'high']=e.target+.10;pair=(round(e.target+.04,2),round(e.target+.06,2))
    else:
        b.loc[b.index[-1],'low']=e.stop-.10;pair=(round(e.stop-.06,2),round(e.stop-.04,2))
    if both:
        b.loc[b.index[-1],'high']=e.target+.10;b.loc[b.index[-1],'low']=e.stop-.10
    quotes=archive.quotes.copy()
    if quote:
        observed=b.index[-1]+pd.Timedelta(minutes=1) if late else b.index[-1]-pd.Timedelta(minutes=1)
        quotes.loc[observed]=pair;quotes=quotes.sort_index()
    return replace(two,frame=replace(two.frame,bars=b),quote=replace(q,quote_archive=replace(archive,quotes=quotes)))

class TestGTerminalQuoteV2(unittest.TestCase):
    def test_gr_second_closed_target_and_stop_native_quote_agree(self):
        s,event,ci,steps=inputs('G1');one,two=steps[:2]
        for status in ('COMPLETED','INVALID'):
            r=rehearse_gr_clean_confirmed_window(s,event,ci,(one,terminal(one,two,status)),allow_verified_terminal=True)
            self.assertEqual(r['status'],'CONFIRMED_TERMINAL_WINDOW_REHEARSED',r)
            self.assertEqual(r['event']['status'],status);self.assertEqual(r['event']['confirmed_age'],2)
            self.assertEqual(r['closed_bar_receipts'][-1]['closed_terminal_proof']['status'],status)
            self.assertIsNone(r['event']['actual_fill']);self.assertIsNone(r['event']['actual_pnl']);self.assertFalse(r['actual_source_verified'])
        print('GR_NATIVE_SECOND_CLOSED_TARGET_AND_STOP_WITH_EXACT_FIRST_QUOTE_NO_FILL')

    def test_gb_second_closed_target_and_stop_native_quote_agree(self):
        one,two=requests('G3')[:2]
        for status in ('COMPLETED','INVALID'):
            r=rehearse_gb_clean_confirmed_window((one,terminal(one,two,status)),allow_verified_terminal=True)
            self.assertEqual(r['status'],'SYNTHETIC_TERMINAL_GB_WINDOW',r)
            self.assertEqual(r['original_status'],status);self.assertEqual(r['confirmed_age'],2)
            self.assertEqual(r['closed_bar_receipts'][-1]['closed_terminal_proof']['status'],status)
            self.assertIsNone(r['actual_fill']);self.assertIsNone(r['actual_pnl']);self.assertFalse(r['actual_source_verified'])
        print('GB_NATIVE_SECOND_CLOSED_TARGET_AND_STOP_WITH_EXACT_FIRST_QUOTE_NO_FILL')

    def test_native_ambiguous_bar_missing_or_open_quote_stays_unknown(self):
        s,event,ci,steps=inputs('G1');one,two=steps[:2]
        for altered in (terminal(one,two,'COMPLETED',quote=False),terminal(one,two,'COMPLETED',both=True),terminal(one,two,'COMPLETED',late=True)):
            r=rehearse_gr_clean_confirmed_window(s,event,ci,(one,altered),allow_verified_terminal=True)
            self.assertEqual(r['status'],'UNKNOWN',r);self.assertIsNone(r['actual_fill'])
        print('MISSING_OR_LATE_QUOTE_AND_NATIVE_BOTH_BARRIER_AMBIGUITY_STAY_UNKNOWN')

    def test_first_reference_already_at_target_is_missed_not_fill(self):
        s,event,ci,steps=inputs('G1');one=steps[0]
        def gap(one):
            e=run_g_adapter(one).events[one.path];b=one.frame.bars.copy();q=one.quote;archive=q.quote_archive
            pair=(round(e.target+.04,2),round(e.target+.06,2))
            b.loc[b.index[-1],'high']=e.target+.1
            quotes=archive.quotes.copy();quotes.loc[q.reference_at]=pair
            correct=replace(q.quote,reference_price=pair[1])
            return replace(one,frame=replace(one.frame,bars=b),quote=replace(q,quote=correct,
                reference_bid=pair[0],reference_ask=pair[1],quote_archive=replace(archive,quotes=quotes)))
        gr=rehearse_gr_clean_confirmed_window(s,event,ci,(gap(one),),allow_verified_terminal=True)
        self.assertEqual(gr['status'],'CONFIRMED_TERMINAL_WINDOW_REHEARSED',gr)
        self.assertEqual(gr['event']['status'],'MISSED');self.assertIsNone(gr['event']['actual_fill'])
        gb=rehearse_gb_clean_confirmed_window((gap(requests('G3')[0]),),allow_verified_terminal=True)
        self.assertEqual(gb['status'],'SYNTHETIC_TERMINAL_GB_WINDOW',gb)
        self.assertEqual(gb['original_status'],'MISSED');self.assertIsNone(gb['actual_fill'])
        print('ORIGINAL_FIRST_REFERENCE_AT_TARGET_NATIVE_MISSED_NOT_EXECUTION')

    def test_later_packet_cannot_reopen_closed_original_terminal(self):
        s,event,ci,steps=inputs('G1');one,two,three=steps[:3]
        altered=terminal(one,two,'COMPLETED')
        def extend(two,three):
            # Exact history and quote prefix extend through the third close.
            # They cannot make a terminal from the second close re-open.
            b=three.frame.bars.copy();b.loc[two.frame.bars.index[-1]]=two.frame.bars.iloc[-1]
            ar=three.quote.quote_archive;known=two.quote.quote_archive.quotes
            quotes=pd.concat([known,ar.quotes.loc[ar.quotes.index>two.cutoff]]).sort_index()
            return replace(three,frame=replace(three.frame,bars=b),quote=replace(three.quote,quote_archive=replace(ar,quotes=quotes)))
        r=rehearse_gr_clean_confirmed_window(s,event,ci,(one,altered,extend(altered,three)),allow_verified_terminal=True)
        self.assertEqual(r['event']['status'],'COMPLETED',r);self.assertEqual(r['event']['confirmed_age'],2);self.assertEqual(r['unused_later_packets'],1)
        one,two,three=requests('G3')[:3];altered=terminal(one,two,'COMPLETED')
        r=rehearse_gb_clean_confirmed_window((one,altered,extend(altered,three)),allow_verified_terminal=True)
        self.assertEqual(r['original_status'],'COMPLETED',r);self.assertEqual(r['confirmed_age'],2);self.assertEqual(r['unused_later_packets'],1)
        print('EARLIEST_VERIFIED_TERMINAL_PRESERVED_DESPITE_LATER_PACKET')
