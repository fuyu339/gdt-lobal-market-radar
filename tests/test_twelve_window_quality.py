import unittest,json
from datetime import datetime,timezone
from src.collectors.twelve_data_bounded import windows
from src.collectors.twelve_window_quality import audit_window_metadata,strict_verified_slot_coverage,_sha

class TwelveQualityMetadata(unittest.TestCase):
    def raw(self,w,labels):
        return {"status":"ok","meta":{"symbol":w.symbol,"interval":w.interval,"timezone":"UTC","exchange_timezone":"Australia/Sydney"},
                "values":[{"datetime":s,"open":"1234.1234567","high":"1235.1234567","low":"1233.1234567","close":"1234.2234567"} for s in labels]}
    def test_metadata_no_prices_digest_and_fixed_calendar_unknown(self):
        w=windows("EUR/USD","1day")[0];labels=["2010-01-01","2010-01-04","2010-01-06","2021-12-30"]
        r=audit_window_metadata(self.raw(w,labels),w,raw_body_sha256="a"*64)
        self.assertEqual(r["accepted_rows"],4)
        self.assertIn("2010-01-05",r["weekday_missing_labels_NOT_PROVED_CLOSED"])
        self.assertIsNone(r["calendar_coverage"]);self.assertFalse(r["formal_OHLC"])
        self.assertEqual(r["raw_body_sha256"],"a"*64)
        self.assertNotIn("1234.1234567",json.dumps(r))
        self.assertEqual(r["metadata_sha256"],_sha({k:v for k,v in r.items() if k!="metadata_sha256"}))
    def test_irregular_H4_never_assume_DST_closure(self):
        w=windows("EUR/USD","4h")[0]
        labels=["2020-04-04 12:00:00","2020-04-04 16:00:00","2020-04-04 21:00:00","2020-04-06 01:00:00"]
        r=audit_window_metadata(self.raw(w,labels),w)
        self.assertGreaterEqual(len(r["irregular_grid_pairs"]),1)
        self.assertTrue(all(z["disposition"]=="IRREGULAR_GRID_NOT_VERIFIED_AS_DST_OR_SESSION" for z in r["irregular_grid_pairs"]))
        self.assertFalse(r["source_output_clock_independently_verified"])
        self.assertTrue(all(z["disposition"]=="MISSING_OR_SESSION_GAP_UNKNOWN" for z in r["observed_gap_intervals"]))
    def test_all_out_of_scope_stamps_rejected(self):
        w=windows("EUR/USD","1day")[0];d=self.raw(w,["2010-01-04","2022-01-01"]);d["values"][0]["close"]="BAD"
        with self.assertRaisesRegex(ValueError,"DAILY_DATE_OUTSIDE"):audit_window_metadata(d,w)
    def test_external_expected_digest_not_authority(self):
        e=("a","b","c")
        self.assertIsNone(strict_verified_slot_coverage(("a","c"),e)["coverage"])
        r=strict_verified_slot_coverage(("a","c"),e,authority_sha256=_sha(e))
        self.assertEqual(r["coverage"],2/3);self.assertEqual(r["missing"],["b"])
        self.assertFalse(r["calendar_authority_independently_verified"]);self.assertFalse(r["formal_research"])
