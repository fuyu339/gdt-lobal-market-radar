"""Synthetic unit fixtures only; never write fabricated bars into data/market.sqlite."""
import lzma,sqlite3,struct,unittest,tempfile
from contextlib import closing
from unittest.mock import patch
from pathlib import Path
from datetime import datetime,date,timedelta,timezone
from src.validators.bars import inspect_bars,weekdays
from src.storage.market_db import connect,store_snapshot
from src.collectors.dukascopy import decode_daily

UTC=timezone.utc
AS_OF=datetime(2024,1,10,tzinfo=UTC)
INSTR={"instrument_id":"V01","symbol":"EURUSD","price_scale":100000,"tick_size":.00001}

def bar(d=1,**updates):
    stamp=datetime(2024,1,d,tzinfo=UTC)
    item={"instrument_id":"V01","source_id":"example","timeframe":"D1",
          "bar_start":stamp.isoformat(),"bar_end":(stamp+timedelta(days=1)).isoformat(),
          "trade_date":stamp.date().isoformat(),"timezone":"UTC","open":1.1,"high":1.2,
          "low":1.0,"close":1.15,"volume":100.,"turnover":None,"bid_ask_type":"BID",
          "tick_size":.00001,"adjustment_type":"NONE","adjustment_factor":None,
          "retrieved_at":AS_OF.isoformat(),"is_closed":1,"revision":0}
    return dict(item,**updates)

def group(rows):
    good,bad,q=inspect_bars(rows,AS_OF)
    q.update(grade="C",status="BLOCKED",research_eligible=False)
    return {"instrument_id":"V01","source_id":"example","valid":good,"rejected":bad,"quality":q}

class DataValidationTests(unittest.TestCase):
    def test_t01_ohlc_invalid(self):
        good,bad,q=inspect_bars([bar(low=1.3)],AS_OF)
        self.assertEqual(len(good),0);self.assertIn("invalid_ohlc",bad[0]["validation_reasons"])

    def test_t02_duplicates_quarantined(self):
        good,bad,q=inspect_bars([bar(),bar(close=1.12)],AS_OF)
        self.assertEqual(len(good),0);self.assertEqual(len(bad),2)
        self.assertEqual(q["rejected_reasons"]["duplicate_session"],2)

    def test_t03_gap_is_reported_not_filled(self):
        expected=weekdays(date(2024,1,1),date(2024,1,3))
        good,bad,q=inspect_bars([bar(1),bar(3)],AS_OF,expected)
        self.assertEqual(q["missing_expected_dates"],["2024-01-02"])
        self.assertEqual(q["coverage"],2/3);self.assertEqual(len(good),2)

    def test_t04_incomplete(self):
        good,bad,q=inspect_bars([bar(10)],AS_OF)
        self.assertEqual(len(good),0);self.assertIn("unclosed_as_of",bad[0]["validation_reasons"])
        good,bad,q=inspect_bars([bar(is_closed=0)],AS_OF)
        self.assertEqual(len(good),0);self.assertIn("not_closed",bad[0]["validation_reasons"])

    def test_zero_volume_flat_removed_not_real_gap(self):
        good,bad,q=inspect_bars([bar(open=1.1,high=1.1,low=1.1,close=1.1,volume=0),bar(2,open=1.5,high=1.6,low=1.4,close=1.5)], AS_OF)
        self.assertEqual(len(good),1);self.assertIn("empty_flat_zero_volume",bad[0]["validation_reasons"])

    def test_real_jump_retained_flagged(self):
        good,bad,q=inspect_bars([bar(1),bar(2,open=1.5,high=1.6,low=1.4,close=1.5)],AS_OF)
        self.assertEqual(len(good),2);self.assertEqual(len(q["jump_flags"]),1)

    def test_unknown_or_naive_timestamps_blocked(self):
        good,bad,q=inspect_bars([bar(bar_end=None)],AS_OF)
        self.assertFalse(good);self.assertIn("unknown_bar_boundary",bad[0]["validation_reasons"])
        good,bad,q=inspect_bars([bar(bar_end="2024-01-02T00:00:00")],AS_OF)
        self.assertFalse(good);self.assertIn("malformed_bar",bad[0]["validation_reasons"])

    def test_invalid_prices(self):
        for v in (float("nan"),0,-1,float("inf")):
            good,bad,q=inspect_bars([bar(close=v)],AS_OF)
            self.assertFalse(good)

    def test_dukascopy_permission_block_before_network(self):
        from src.collectors.collect import download_dukascopy,fetch
        with patch("src.collectors.collect.fetch", side_effect=AssertionError("network must not be called")):
            group,logs=download_dukascopy(INSTR,date(2024,1,1),date(2024,1,2),AS_OF)
            self.assertEqual(group["quality"]["status"],"BLOCKED_PERMISSION")
            self.assertFalse(group["quality"]["research_eligible"])
            self.assertEqual(group["valid"],[])
            self.assertFalse(logs[0]["network_request"])
        with patch("urllib.request.urlopen", side_effect=AssertionError("network must not be called")):
            blob,log=fetch("https://datafeed.dukascopy.com/datafeed/EURUSD/2024/BID_candles_day_1.bi5","V01","dukascopy_bid_d1")
            self.assertIsNone(blob)
            self.assertEqual(log["status"],"BLOCKED_PERMISSION")

    def test_histdata_redirect_rejects_unofficial(self):
        from src.collectors.histdata import OfficialHistDataRedirect
        handler=OfficialHistDataRedirect()
        for url in ("http://www.histdata.com/get.php","https://evil.example/get.php","https://paypal.com/get.php"):
            with self.assertRaises(ValueError):handler.redirect_request(None,None,302,None,None,url)

    def test_decoder_synthetic_layout(self):
        payload=lzma.compress(struct.pack(">IIIIIf",86400,110000,115000,100000,120000,23.0))
        rows=decode_daily(payload,INSTR,2024,AS_OF,date(2024,1,1),date(2024,1,2),cutoff_utc=AS_OF)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["trade_date"],"2024-01-02")
        self.assertEqual((rows[0]["open"],rows[0]["high"],rows[0]["low"],rows[0]["close"]), (1.1,1.2,1.,1.15))

    def test_decoder_rejects_bad_offset(self):
        payload=lzma.compress(struct.pack(">IIIIIf",60,110000,115000,100000,120000,23.0))
        with self.assertRaises(ValueError):
            decode_daily(payload,INSTR,2024,AS_OF,date(2024,1,1),date(2024,1,2),cutoff_utc=AS_OF)

    def test_candidate_never_formal_and_revisions_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            with closing(connect(Path(tmp)/"fixture.sqlite")) as db:
                a=store_snapshot(db,[INSTR],[group([bar()])],[],AS_OF.isoformat(),"test")
                b=store_snapshot(db,[INSTR],[group([bar()])],[],AS_OF.isoformat(),"test")
                self.assertEqual(a,b)
                c=store_snapshot(db,[INSTR],[group([bar(close=1.16)])],[],AS_OF.isoformat(),"test")
                self.assertNotEqual(a,c)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM raw_bars").fetchone()[0],2)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM research_bars").fetchone()[0],0)
                self.assertEqual(db.execute("SELECT revision FROM raw_bars ORDER BY revision").fetchall(),[(0,),(1,)])
                self.assertEqual(db.execute("SELECT COUNT(*) FROM clean_bars").fetchone()[0],2)

    def test_t29_empty_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            with closing(connect(Path(tmp)/"fixture.sqlite")) as db:
                store_snapshot(db,[INSTR],[group([])],[],AS_OF.isoformat(),"test")
                self.assertEqual(db.execute("SELECT COUNT(*) FROM research_bars").fetchone()[0],0)
                self.assertEqual(db.execute("SELECT status, research_eligible FROM data_quality").fetchone(),("BLOCKED",0))

if __name__=="__main__":unittest.main()
