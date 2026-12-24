import unittest
from datetime import datetime,timedelta
from src.collectors.twelve_data_bounded import *
class TwelveDataBoundedTests(unittest.TestCase):
    def test_metadata_and_bounded_windows_no_unapproved_gold_price_requests(self):
        probes=metadata_preflight()
        self.assertEqual(len(probes),24)
        self.assertTrue(all(x["path"] in ("/symbol_search","/earliest_timestamp") for x in probes))
        with self.assertRaisesRegex(ValueError,"SYMBOL"):windows("XAU/USD","1day")
        self.assertEqual(len(windows("EUR/USD","1day")),1)
        self.assertEqual(len(windows("EUR/USD","1h")),5)
        self.assertEqual(len(windows("EUR/USD","4h")),2)
        for interval,d in PERIOD.items():
            ws=windows("EUR/USD",interval)
            for w in ws:
                a=datetime.fromisoformat(w.start_date);b=datetime.fromisoformat(w.end_date)
                self.assertLessEqual(b-a+timedelta(seconds=1),d*ROW_LIMIT)
                self.assertLess(b+d,datetime(2022,1,1))
                self.assertEqual(w.parameters()["timezone"],"UTC")
            for a,b in zip(ws,ws[1:]):
                self.assertEqual(datetime.fromisoformat(a.end_date)+timedelta(seconds=1),datetime.fromisoformat(b.start_date))
    def test_complete_scope_validated_before_ohlc_parse(self):
        w=windows("EUR/USD","1day")[0]
        def wrap(rows):return {"status":"ok","meta":{"symbol":w.symbol,"interval":w.interval},"values":rows}
        p={"datetime":"2010-01-04","open":"1","high":"2","low":"0.5","close":"1.5"}
        y=qa_response(wrap([p]),w)
        self.assertEqual(y["row_count"],1);self.assertFalse(y["formal_OHLC"])
        with self.assertRaisesRegex(ValueError,"OUTSIDE"):qa_response(wrap([{"datetime":"2022-01-01"}]),w)
        with self.assertRaisesRegex(ValueError,"DUPLICATE"):qa_response(wrap([p,p]),w)
        with self.assertRaisesRegex(ValueError,"ENVELOPE"):qa_response(wrap([{**p,"high":"1"}]),w)
