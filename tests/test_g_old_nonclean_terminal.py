"""Original old frozen G, exact closed terminal quote proof, synthetic only."""
from dataclasses import replace
import unittest
from tests.test_g_old_fixed_terminal import old_req
from tests.test_historical_lifecycle_v2_gr_confirmed import inputs
from tests.test_gb_confirmed_quote_v2 import requests as gb_requests
from tests.test_g_terminal_quote_v2 import terminal
from src.production.integration.g_old_terminal import old_technical_phase,old_closed_terminal_window
from src.production.integration.historical_inventory import _digest
from src.production.integration.g_adapter import run_g_adapter

class OldNoncleanTerminal(unittest.TestCase):
    def fixture(self,path):
        s,_,_,rr=inputs('G1')
        if path=='G3':
            rr=gb_requests('G3')
            s=replace(s,rule='G3',snapshot_id=rr[0].frame.snapshot_id)
            s=replace(s,slot_id=_digest([s.method,s.instrument_id,s.snapshot_id,s.timeframe,s.cutoff,s.rules_hash,s.direction,s.rule,s.prior_as_of,s.zone_id,s.zone_version]))
        rr=tuple(old_req(q,gb=path=='G3')for q in rr[:3])
        return s,rr
    def phase(self,s,q):
        return old_technical_phase(s,q.frame.bars,q.zone.zone,q.obstacles.obstacles,symbol=q.frame.symbol,tick=.01)
    def test_old_gr_gb_exact_original_second_closed_terminal(self):
        for path in ('G1','G3'):
            s,(one,two,_)=self.fixture(path)
            for status in ('COMPLETED','INVALID'):
                altered=terminal(one,two,status)
                phase=self.phase(s,altered)
                out=old_closed_terminal_window(s,phase,(one,altered),synthetic=True)
                self.assertEqual(out['status'],status,out);self.assertEqual(len(out['receipts']),2)
                self.assertEqual(out['receipts'][-1]['closed_terminal_proof']['status'],status)
                self.assertEqual(one.zone.zone.frozen_idx,40)
                self.assertIsNone(out['actual_fill']);self.assertIsNone(out['actual_pnl']);self.assertFalse(out['actual_source_verified'])
        print('OLD GR AND GB TRUE FROZEN ORIGIN NATIVE FIRST DEFINITE CLOSED QUOTE TERMINALS ONLY')
    def test_old_ambiguous_or_missing_quote_and_short_live_tape_not_terminal(self):
        s,(one,two,three)=self.fixture('G1')
        with self.assertRaisesRegex(ValueError,'SIXTH_NOT_PROVED'):
            old_closed_terminal_window(s,self.phase(s,one),(one,),synthetic=True)
        for altered in (terminal(one,two,'COMPLETED',quote=False),terminal(one,two,'COMPLETED',both=True),terminal(one,two,'COMPLETED',late=True)):
            with self.assertRaises(ValueError):
                old_closed_terminal_window(s,self.phase(s,altered),(one,altered),synthetic=True)
        # Later native packet may not reopen the exact earlier verified event.
        altered=terminal(one,two,'COMPLETED')
        # The native terminal loop must deliberately not consume this later
        # packet; its otherwise incompatible quote history cannot resurrect.
        out=old_closed_terminal_window(s,self.phase(s,altered),(one,altered,three),synthetic=True)
        self.assertEqual(out['status'],'COMPLETED');self.assertEqual(len(out['receipts']),2);self.assertEqual(out['unused_later_packets'],1)
        self.assertIsNone(out['actual_fill'])
        print('OLD SHORT ACTIVE, MISSING/LATE/BOTH BARRIER UNKNOWN; LATER PACKET CANNOT REOPEN')

    def test_old_first_reference_at_target_is_missed_not_execution(self):
        for path in ('G1','G3'):
            s,(one,_,_)=self.fixture(path)
            e=run_g_adapter(one).events[one.path]
            b=one.frame.bars.copy();q=one.quote;ar=q.quote_archive
            pair=(round(e.target+.04,2),round(e.target+.06,2))
            b.loc[b.index[-1],'high']=e.target+.1
            quotes=ar.quotes.copy();quotes.loc[q.reference_at]=pair
            altered=replace(one,frame=replace(one.frame,bars=b),quote=replace(q,quote=replace(q.quote,reference_price=pair[1]),
                    reference_bid=pair[0],reference_ask=pair[1],quote_archive=replace(ar,quotes=quotes)))
            result=old_closed_terminal_window(s,self.phase(s,altered),(altered,),synthetic=True)
            self.assertEqual(result['status'],'MISSED');self.assertEqual(len(result['receipts']),1)
            self.assertIsNone(result['actual_fill']);self.assertIsNone(result['actual_pnl'])
            self.assertFalse(result['actual_source_verified'])
        print('OLD GR AND GB FIRST AVAILABLE REFERENCE AT TARGET MISSED NOT FILL')
