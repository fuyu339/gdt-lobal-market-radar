"""Metadata-probe fixtures only. No genuine account, key, API or Windows."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing,redirect_stdout
from unittest.mock import patch
import io,json,sqlite3,unittest
from src.collectors import windows_twelve_data_local as c
from src.collectors import windows_twelve_metadata_probe as p
from src.collectors import windows_twelve_network_guard as guard
from src.collectors.twelve_data_bounded import windows
from src.collectors.twelve_data_transport import FixtureTransport,_sha
from dataclasses import asdict

NOW=datetime(2026,12,24,tzinfo=timezone.utc)
MARKER="INVENTED_METADATA_RESPONSE_NEVER_STORED"
def response(symbol="EUR/USD",plan="Basic",current=1,daily=100):
    intraday="2019-09-20 00:00:00"
    unix=int(datetime(2019,9,20,tzinfo=timezone.utc).timestamp())
    return {"api_usage":{"timestamp":"2026-12-24 00:00:00","current_usage":current,"plan_limit":8,"daily_usage":daily,"plan_daily_limit":800,"plan_category":"basic"},
        "symbol_search":{"status":"ok","data":[{"symbol":symbol,"access":{"plan":plan},"instrument_name":MARKER}]},
        "earliest:1day":{"datetime":"1980-01-01","unix_time":315532800},
        "earliest:1h":{"datetime":intraday,"unix_time":unix},
        "earliest:4h":{"datetime":intraday,"unix_time":unix}}

class MetadataProbeTests(unittest.TestCase):
    def run_fixture(self,root,r,symbol="EUR/USD"):
        return p.probe_fixture(Path(root),symbol,p.ProbeFixture(json.dumps(r).encode()),lambda:NOW)
    def test_exact_metadata_only_routes_shared_ledger_no_prices_or_raw_body(self):
        with TemporaryDirectory() as d:
            root=Path(d);r=self.run_fixture(root,response())
            self.assertEqual(r["status"],"METADATA_PROBE_ONLY");self.assertEqual(r["started_metadata_requests"],5)
            self.assertEqual(r["usage"]["plan_category"],"basic");self.assertEqual(r["earliest_metadata"]["1day"]["clock"],"SOURCE_NATIVE_DAILY_NOT_NY17")
            self.assertEqual(r["earliest_metadata"]["1h"]["earliest_label"],"2019-09-20 00:00:00")
            self.assertEqual(r["actual_price_rows"],0);self.assertEqual(r["price_entitlement"],"NOT_VERIFIED")
            self.assertNotIn(MARKER,json.dumps(r))
            with closing(sqlite3.connect(root/c.DB_NAME)) as db:
                self.assertEqual([x[0] for x in db.execute("select interval from attempts order by id")],
                    ["probe:api_usage","probe:symbol_search","probe:earliest:1day","probe:earliest:1h","probe:earliest:4h"])
                self.assertEqual(db.execute("select count(*) from bars").fetchone(),(0,));self.assertEqual(db.execute("select count(*) from pages").fetchone(),(0,))
            self.assertFalse(any(MARKER.encode() in f.read_bytes() for f in root.iterdir() if f.is_file()))
            # Same account's price fixture consumes same rolling local quota.
            w=windows("EUR/USD","1day")[0]
            x={"status":"ok","meta":{"symbol":w.symbol,"interval":w.interval},"values":[{"datetime":w.start_date,"open":"100","high":"105","low":"95","close":"102"}]}
            f=FixtureTransport(json.dumps({_sha(asdict(w)):{"kind":"OK","response":x}}).encode())
            for _ in range(2):c.collect_fixture(root,symbol=w.symbol,interval=w.interval,transport=f,clock=lambda:NOW,refresh=True)
            with self.assertRaisesRegex(RuntimeError,"LOCAL_RESERVED_QUOTA_STOP"):
                c.collect_fixture(root,symbol=w.symbol,interval=w.interval,transport=f,clock=lambda:NOW,refresh=True)
    def test_quota_paid_plan_unknown_shape_and_higher_symbol_stop(self):
        for current,daily in ((3,100),(0,786)):
            with self.subTest(current=current,daily=daily),TemporaryDirectory() as d:
                r=self.run_fixture(Path(d),response(current=current,daily=daily))
                self.assertEqual(r["status"],"METADATA_PROBE_STOPPED_QUOTA");self.assertEqual(r["started_metadata_requests"],1)
        for field,value in (("plan_category","grow"),("plan_limit",9),("plan_daily_limit",None),("timestamp","2025-01-01 00:00:00")):
            with self.subTest(field=field),TemporaryDirectory() as d:
                raw=response();raw["api_usage"][field]=value
                with self.assertRaisesRegex(RuntimeError,"PROBE_PLAN_OR_QUOTA_UNVERIFIED"):self.run_fixture(Path(d),raw)
                with closing(sqlite3.connect(Path(d)/c.DB_NAME)) as db:
                    self.assertEqual(db.execute("select count(*) from attempts").fetchone(),(1,))
        with TemporaryDirectory() as d:
            r=self.run_fixture(Path(d),response("XAU/USD","Grow"),"XAU/USD")
            self.assertEqual(r["status"],"METADATA_PROBE_STOPPED_HIGHER_OR_UNKNOWN_PLAN");self.assertEqual(r["started_metadata_requests"],2)
            self.assertNotIn("1day",r["earliest_metadata"])
    def test_probe_preflights_existing_shared_local_ledger(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            with c._lock(root,fixture=True),c._db(root,c.LANE_FIXTURE) as db:
                with c._transaction(db):
                    for i in range(3):db.execute("insert into attempts(requested_us,symbol,interval,window_id,outcome) values(?,?,?,?,?)",(c._us(NOW),"EUR/USD","1day","fixture","PENDING"))
            r=self.run_fixture(root,response())
            self.assertEqual(r["status"],"METADATA_PROBE_STOPPED_LOCAL_QUOTA")
            self.assertEqual(r["started_metadata_requests"],0)
            with closing(sqlite3.connect(root/c.DB_NAME)) as db:self.assertEqual(db.execute("select count(*) from attempts").fetchone(),(3,))
    def test_metadata_exact_symbol_and_utc_conflict_price_response_refused(self):
        for change,code in (("ambiguous","PROBE_SYMBOL_METADATA_UNVERIFIED"),("clock","PROBE_EARLIEST_METADATA_UNVERIFIED"),("price","PROBE_METADATA_RESPONSE_BLOCKED")):
            with self.subTest(change=change),TemporaryDirectory() as d:
                raw=response()
                if change=="ambiguous":raw["symbol_search"]["data"]*=2
                elif change=="clock":raw["earliest:1h"]["unix_time"]+=1
                else:raw["symbol_search"]["values"]=[{"close":MARKER}]
                with self.assertRaisesRegex(RuntimeError,code):self.run_fixture(Path(d),raw)
                self.assertFalse(any(MARKER.encode() in f.read_bytes() for f in Path(d).iterdir() if f.is_file()))
    def test_proxy_names_detected_without_accessing_values(self):
        class NamesOnly:
            def __iter__(self):return iter(["HTTPS_PROXY"])
            def __getitem__(self,k):raise AssertionError("proxy value read")
        with patch.object(guard.os,"environ",NamesOnly()):
            with self.assertRaisesRegex(PermissionError,"LOCAL_PROXY_CONFIGURED_STOP"):guard.require_no_configured_proxy()
    def test_exact_http_targets_mocked_no_price_no_redirect_or_credential_in_url(self):
        with patch.object(c,"_is_windows",return_value=True),patch.object(p,"require_no_configured_proxy"):
            client=p._ProbeHttps(p._CAPABILITY,"synthetic-fixture-value","XAU/USD")
            seen=[]
            class Resp:
                status=200
                def __enter__(self):return self
                def __exit__(self,*a):return False
                def read(self,n):return b"{}"
            class Conn:
                def set_debuglevel(self,d):self.debug=d
                def request(self,method,target,headers):seen.append((method,target,headers["Authorization"]))
                def getresponse(self):return Resp()
                def close(self):pass
            with patch.object(p.http.client,"HTTPSConnection",return_value=Conn()) as f:
                for name,_ in p.targets("XAU/USD"):client.fetch(name)
                with self.assertRaises(PermissionError):client.fetch("time_series")
                self.assertEqual(f.call_count,5)
            self.assertEqual([x[1] for x in seen],[t for _,t in p.targets("XAU/USD")])
            for method,target,header in seen:
                self.assertEqual(method,"GET");self.assertNotIn("synthetic",target);self.assertNotIn("time_series",target)
                self.assertEqual(header,"apikey synthetic-fixture-value")
            client.close()
    def test_cli_probe_nonwindows_no_key_no_files(self):
        with TemporaryDirectory() as d,patch.object(c,"_is_windows",return_value=False),patch.object(c.getpass,"getpass",side_effect=AssertionError("getpass called")):
            out=io.StringIO()
            with redirect_stdout(out):self.assertEqual(c.main(["probe","--private-root",d,"--symbol","EUR/USD"]),2)
            self.assertIn("REAL_TRANSPORT_LOCAL_WINDOWS_CONSOLE_ONLY",out.getvalue())
            self.assertEqual(list(Path(d).iterdir()),[])

if __name__=="__main__":unittest.main()
