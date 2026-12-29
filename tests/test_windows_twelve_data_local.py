"""Offline-only synthetic Windows local collector verification.

Actual Windows OS/credential input/provider network not exercised on Linux.
Windows byte-lock and HTTP request protocol are mocked; SQLite and POSIX
process-restart behavior use actual temporary files and child processes.
"""
from contextlib import closing, redirect_stdout
from dataclasses import asdict, replace
from datetime import datetime, timezone, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import io
import json
import os
import select
import sqlite3
import subprocess
import sys
import unittest
import warnings

from src.collectors import windows_twelve_data_local as c
from src.collectors.twelve_data_bounded import windows, CORE, CUT, PERIOD
from src.collectors.twelve_data_transport import FixtureTransport, _sha

NOW=datetime(2026,1,1,tzinfo=timezone.utc)
MARKER="SYNTHETIC_UNEXPECTED_SOURCE_VALUE_NO_OUTPUT"


def raw(w,close="101",stamp=None):
    return {"status":"ok","meta":{"symbol":w.symbol,"interval":w.interval,"exchange_timezone":"Australia/Sydney"},
            "values":[{"datetime":stamp or w.start_date,"open":"100","high":"105","low":"95","close":close}]}


def entries(*xs):return FixtureTransport(json.dumps({_sha(asdict(w)):value for w,value in xs}).encode())


def fixture(sym="EUR/USD",interval="1day",close="101",skip=()):
    return entries(*[(w,{"kind":"OK","response":raw(w,close)}) for i,w in enumerate(windows(sym,interval)) if i not in skip])


def accepted(root):
    a=c.acceptance_template()
    a.update(private_root_absolute=str(root),approved_symbols=["EUR/USD"],approved_intervals=["1day","1h"],
             accepted_at_utc=(NOW-timedelta(days=1)).isoformat(),verified_until_utc=(NOW+timedelta(days=1)).isoformat())
    for f in c.ACCEPTANCE_FLAGS:a[f]=True
    for f in c.EVIDENCE_FIELDS:a[f]="a"*64
    return a


class WindowsLocalTests(unittest.TestCase):
    def run_fixture(self,root,sym="EUR/USD",interval="1day",data=None,refresh=False,now=NOW):
        return c.collect_fixture(Path(root),symbol=sym,interval=interval,transport=data if data is not None else fixture(sym,interval),
                                 clock=lambda:now,refresh=refresh)

    def test_default_plan_no_secret_and_exact_cutoff(self):
        with patch.object(c.http.client,"HTTPSConnection",side_effect=AssertionError("no actual network")), patch.object(c.getpass,"getpass",side_effect=AssertionError("no credential")):
            out=io.StringIO()
            with redirect_stdout(out):self.assertEqual(c.main([]),0)
            x=json.loads(out.getvalue())
            self.assertEqual(x["status"],"OFFLINE_PLAN_ONLY")
            self.assertEqual(set(x["symbols"]),set(CORE));self.assertNotIn("XAU/USD",x["symbols"])
            self.assertEqual(sum(r["count"] for r in x["windows"]),40)
            for s in CORE:
                for i in c.INTERVALS:
                    for w in windows(s,i):
                        target=c._request_target(w)
                        self.assertTrue(target.startswith("/time_series?"));self.assertNotIn("apikey",target)
                        if i=="1day":self.assertLessEqual(w.end_date,"2021-12-30")
                        else:
                            end=datetime.strptime(w.end_date,"%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                            self.assertLess(end+PERIOD[i],CUT)
            with patch.object(c,"_is_windows",return_value=False):
                with TemporaryDirectory() as d:
                    out=io.StringIO()
                    with redirect_stdout(out):
                        self.assertEqual(c.main(["collect","--private-root",d,"--acceptance",str(Path(d)/"absent.json"),"--symbol","EUR/USD","--interval","1day"]),2)
                    self.assertIn("REAL_TRANSPORT_LOCAL_WINDOWS_CONSOLE_ONLY",out.getvalue())
                    self.assertEqual(list(Path(d).iterdir()),[])

    def test_acceptance_requires_current_exact_root_entitlement_and_no_publication(self):
        with TemporaryDirectory() as d:
            p=Path(d);a=accepted(p)
            c._check_acceptance(a,p,NOW,"EUR/USD","1day")
            for flag in c.ACCEPTANCE_FLAGS:
                with self.assertRaises(PermissionError):c._check_acceptance({**a,flag:False},p,NOW)
            for field in c.EVIDENCE_FIELDS:
                with self.assertRaises(PermissionError):c._check_acceptance({**a,field:""},p,NOW)
            with self.assertRaises(PermissionError):c._check_acceptance(a,p,NOW+timedelta(days=2))
            with self.assertRaises(PermissionError):c._check_acceptance(a,p,NOW,"XAU/USD","1day")
            with self.assertRaises(PermissionError):c._check_acceptance({**a,"private_root_absolute":"/unapproved"},p,NOW)
            with self.assertRaises(PermissionError):c._check_acceptance({**a,"unexpected":MARKER},p,NOW)

    def test_mocked_https_protocol_fixed_tls_header_redirect_and_no_body_on_errors(self):
        w=windows("EUR/USD","1day")[0]
        with TemporaryDirectory() as d:
            root=Path(d);a=accepted(root)
            with patch.object(c,"_is_windows",return_value=True):
                client=c._WindowsHttps(c._LIVE_CAPABILITY,"synthetic-fixture-value",a,root)
                for status,expected in ((200,None),(429,"SOURCE_QUOTA_STOP"),(401,"SAFE_BINDING_VALUE_UNAVAILABLE"),(302,"SOURCE_REDIRECT_BLOCKED")):
                    with self.subTest(status=status):
                        class Response:
                            def __init__(self):self.status=status;self.read_called=False
                            def __enter__(self):return self
                            def __exit__(self,*args):return False
                            def read(self,n):self.read_called=True;return json.dumps(raw(w)).encode()
                        class Conn:
                            def __init__(self):self.response=Response();self.closed=False
                            def request(self,*args,**kw):self.args=args;self.kw=kw
                            def getresponse(self):return self.response
                            def set_debuglevel(self,v):self.debug=v
                            def close(self):self.closed=True
                        conn=Conn()
                        with patch.object(c,"require_no_configured_proxy"),patch.object(c.http.client,"HTTPSConnection",return_value=conn) as factory:
                            if expected:
                                with self.assertRaisesRegex(RuntimeError,expected):client.fetch(w,NOW)
                                self.assertFalse(conn.response.read_called)
                            else:self.assertEqual(client.fetch(w,NOW)["status"],"ok")
                            self.assertEqual(factory.call_args.args,("api.twelvedata.com",443))
                            self.assertEqual(conn.args[0],"GET")
                            self.assertIn("start_date=",conn.args[1]);self.assertNotIn("synthetic",conn.args[1])
                            self.assertEqual(conn.kw["headers"]["Authorization"],"apikey synthetic-fixture-value")
                            self.assertEqual(conn.debug,0);self.assertTrue(conn.closed)
                client.close()

    def test_tls_context_enforces_certificate_and_hostname_without_keylog(self):
        with patch.object(c.ssl,"create_default_context",side_effect=AssertionError("ambient keylog capable helper prohibited")):
            context=c._verified_tls_context()
            self.assertEqual(context.verify_mode,c.ssl.CERT_REQUIRED)
            self.assertTrue(context.check_hostname)
            self.assertIsNone(context.keylog_filename)

    def test_status_uses_readonly_sqlite_and_never_exposes_geometry_rows(self):
        with TemporaryDirectory() as d:
            root=Path(d);w=windows("EUR/USD","1day")[0]
            # Synthetic local-lane stand-in to exercise read-only status.
            # No real provider or Windows path access.
            with c._lock(root,fixture=True),c._db(root,c.LANE_LOCAL) as db:
                att=c._attempt(db,w,NOW);c._persist(db,w,[("2010-01-01","100","105","95","101")],NOW,att)
            before=(root/c.DB_NAME).read_bytes()
            real_lock=c._lock
            with patch.object(c,"_lock",side_effect=lambda r:real_lock(r,fixture=True)):
                x=c._status_only(root)
            self.assertEqual(x["status"],"LOCAL_PRIVATE_AGGREGATE_ONLY")
            self.assertEqual(x["latest_geometry_rows"],1)
            self.assertNotIn("open",x);self.assertNotIn("data_sha256",x)
            self.assertEqual(before,(root/c.DB_NAME).read_bytes())

    def test_mocked_getpass_rejects_unavailable_console_and_echo_fallback(self):
        with patch.object(c,"_is_windows",return_value=False),patch.object(c.getpass,"getpass",side_effect=AssertionError("getter called")):
            with self.assertRaises(PermissionError):c._local_secret()
        def bad(_):
            warnings.warn("fixture",c.getpass.GetPassWarning)
            return "not-used"
        with patch.object(c,"_is_windows",return_value=True),patch.object(c.sys.stdin,"isatty",return_value=True),patch.object(c.sys.stderr,"isatty",return_value=True),patch.object(c.getpass,"getpass",side_effect=bad):
            with self.assertRaisesRegex(PermissionError,"LOCAL_CREDENTIAL_INPUT_ABORTED"):c._local_secret()

    def test_sqlite_revisions_resume_unique_rows_and_output_no_prices(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            one=self.run_fixture(root)
            two=self.run_fixture(root,data=FixtureTransport(b"{}"))
            self.assertEqual(one,two);self.assertEqual(one["completed_windows"],1)
            self.assertFalse(one["formal_OHLC"]);self.assertFalse(one["B_daily_radar"]);self.assertFalse(one["C_publication"])
            self.assertNotIn("open",one);self.assertNotIn("data_sha256",one)
            same=self.run_fixture(root,refresh=True)
            self.assertEqual(same["page_revisions"],1);self.assertEqual(same["attempt_outcomes"]["SUCCESS_SAME"],1)
            rev=self.run_fixture(root,data=fixture(close="102"),refresh=True)
            self.assertEqual(rev["page_revisions"],2);self.assertEqual(rev["latest_geometry_rows"],1)
            with closing(sqlite3.connect(root/c.DB_NAME)) as db:
                self.assertEqual(db.execute("select count(*) from bars").fetchone(),(2,))
                self.assertEqual(db.execute("select count(*) from bar_identity").fetchone(),(1,))
                self.assertEqual(db.execute("select count(*) from attempts").fetchone(),(3,))
                self.assertEqual(db.execute("pragma integrity_check").fetchone(),("ok",))

    def test_reserved_quota_counts_failed_and_cross_symbol_and_rolling_day(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            for _ in range(7):self.run_fixture(root,refresh=True)
            with self.assertRaisesRegex(RuntimeError,"LOCAL_RESERVED_QUOTA_STOP"):
                self.run_fixture(root,sym="GBP/USD")
            ok=self.run_fixture(root,sym="GBP/USD",now=NOW+timedelta(seconds=61))
            self.assertEqual(sum(ok["attempt_outcomes"].values()),8)
        with TemporaryDirectory() as d:
            root=Path(d);w=windows("EUR/USD","1day")[0]
            with c._lock(root,fixture=True),c._db(root,c.LANE_FIXTURE) as db:
                with c._transaction(db):
                    db.executemany("insert into attempts(requested_us,symbol,interval,window_id,outcome) values(?,?,?,?,?)",
                        [(c._us(NOW-timedelta(seconds=100*(790-i))),w.symbol,w.interval,_sha(asdict(w)),"PENDING") for i in range(790)])
                with self.assertRaisesRegex(RuntimeError,"LOCAL_RESERVED_QUOTA_STOP"):c._attempt(db,w,NOW)
                self.assertEqual(db.execute("select count(*) from attempts").fetchone(),(790,))

    def test_four_failure_modes_persist_attempt_and_resume_no_refetch(self):
        ws=windows("EUR/USD","1h")
        for kind,reason in (("HTTP_429","SOURCE_QUOTA_STOP"),("NETWORK_FAILURE","SOURCE_TRANSPORT_BLOCKED"),("INVALID_CREDENTIAL","SAFE_BINDING_VALUE_UNAVAILABLE"),("REDIRECT","SOURCE_REDIRECT_BLOCKED")):
            with self.subTest(kind=kind),TemporaryDirectory() as d:
                root=Path(d);data=entries((ws[0],{"kind":"OK","response":raw(ws[0])}),(ws[1],{"kind":kind,"body":MARKER}))
                with self.assertRaisesRegex(RuntimeError,reason) as exc:self.run_fixture(root,interval="1h",data=data)
                self.assertNotIn(MARKER,str(exc.exception))
                self.assertFalse(any(MARKER.encode() in p.read_bytes() for p in root.iterdir() if p.is_file()))
                out=self.run_fixture(root,interval="1h",data=fixture(interval="1h",skip=(0,)))
                self.assertEqual(out["completed_windows"],len(ws))
                self.assertEqual(out["page_revisions"],len(ws))
                self.assertEqual(sum(out["attempt_outcomes"].values()),len(ws)+1)
                self.assertEqual(out["attempt_outcomes"][reason],1)

    def test_date_timezone_price_abnormalities_rejected_before_storage(self):
        w=windows("EUR/USD","1day")[0]
        bad=raw(w,close=MARKER);bad["values"].append({**bad["values"][0],"datetime":"2022-01-01"})
        with TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaisesRegex(RuntimeError,"DAILY_DATE_OUTSIDE"):
                self.run_fixture(root,data=entries((w,{"kind":"OK","response":bad})))
            with closing(sqlite3.connect(root/c.DB_NAME)) as db:
                self.assertEqual(db.execute("select count(*) from pages").fetchone(),(0,))
                self.assertEqual(db.execute("select count(*) from bars").fetchone(),(0,))
                self.assertEqual(db.execute("select count(*) from attempts").fetchone(),(1,))
            self.assertFalse(any(MARKER.encode() in p.read_bytes() for p in root.iterdir() if p.is_file()))
        w=windows("EUR/USD","1h")[0];bad=raw(w,close=MARKER);bad["meta"]["timezone"]="America/New_York"
        with TemporaryDirectory() as d:
            with self.assertRaisesRegex(RuntimeError,"INTRADAY_OUTPUT_CLOCK_CONFLICT"):
                self.run_fixture(Path(d),interval="1h",data=entries((w,{"kind":"OK","response":bad})))

    def test_atomic_page_rollback_and_pending_attempt_preserved(self):
        with TemporaryDirectory() as d:
            root=Path(d);w=windows("EUR/USD","1day")[0]
            with c._lock(root,fixture=True),c._db(root,c.LANE_FIXTURE) as db:
                att=c._attempt(db,w,NOW)
                # First valid row will have inserted page and identity before
                # the conflicting second row triggers a real transaction rollback.
                rows=[(w.start_date,"100","105","95","101"),("2010-01-02","100","105","95","101")]
                db.execute("insert into bar_identity values(?,?,?,?)",(w.symbol,w.interval,rows[1][0],"other-window"))
                with self.assertRaisesRegex(ValueError,"DUPLICATE_TIMESTAMP_ACROSS_WINDOWS"):c._persist(db,w,rows,NOW,att)
                self.assertEqual(db.execute("select count(*) from pages").fetchone(),(0,))
                self.assertEqual(db.execute("select count(*) from bars").fetchone(),(0,))
                self.assertEqual(db.execute("select count(*) from bar_identity").fetchone(),(1,))
                self.assertEqual(db.execute("select outcome from attempts").fetchone(),("PENDING",))

    def test_tampered_page_hash_blocks_resume(self):
        with TemporaryDirectory() as d:
            root=Path(d);self.run_fixture(root)
            with closing(sqlite3.connect(root/c.DB_NAME)) as db:
                db.execute("update bars set close='102'");db.commit()
            with self.assertRaisesRegex(ValueError,"PRIVATE_PAGE_HASH_MISMATCH"):
                self.run_fixture(root,data=FixtureTransport(b"{}"))
            with closing(sqlite3.connect(root/c.DB_NAME)) as db:self.assertEqual(db.execute("select count(*) from attempts").fetchone(),(1,))

    @unittest.skipUnless(os.name=="posix","Actual POSIX process crash analogue; Windows kernel lock runtime NOT_RUN")
    def test_actual_kill_while_second_attempt_pending_lock_and_resume(self):
        with TemporaryDirectory() as d:
            root=Path(d);payload=fixture(interval="1h")
            child="""import sys,time
from datetime import datetime,timezone
from src.collectors import windows_twelve_data_local as c
from src.collectors.twelve_data_transport import FixtureTransport
old=c._fixture_fetch
calls=0
def stall(t,w):
 global calls
 calls+=1
 if calls==2:
  print("SECOND_ATTEMPT_DURABLE",flush=True)
  time.sleep(60)
 return old(t,w)
c._fixture_fetch=stall
c.collect_fixture(sys.argv[1],symbol="EUR/USD",interval="1h",transport=FixtureTransport(sys.argv[2].encode()),clock=lambda:datetime(2026,1,1,tzinfo=timezone.utc))"""
            proc=subprocess.Popen([sys.executable,"-c",child,d,payload.payload.decode()],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            try:
                r,_,_=select.select([proc.stdout],[],[],10)
                self.assertTrue(r,"synthetic child did not reach second attempt")
                self.assertEqual(proc.stdout.readline(),b"SECOND_ATTEMPT_DURABLE\n")
                inode=(root/c.LOCK_NAME).stat().st_ino
                with self.assertRaisesRegex(RuntimeError,"PRIVATE_COLLECTOR_ALREADY_RUNNING"):
                    self.run_fixture(root,interval="1h",data=payload)
                proc.kill();proc.communicate(timeout=5)
                self.assertLess(proc.returncode,0)
            finally:
                if proc.poll() is None:proc.kill();proc.communicate(timeout=5)
            with closing(sqlite3.connect(root/c.DB_NAME)) as db:
                self.assertEqual(db.execute("select outcome from attempts order by id").fetchall(),[("SUCCESS",),("PENDING",)])
                self.assertEqual(db.execute("select count(*) from pages").fetchone(),(1,))
            out=self.run_fixture(root,interval="1h",data=fixture(interval="1h",skip=(0,)))
            self.assertEqual(out["completed_windows"],5);self.assertEqual(sum(out["attempt_outcomes"].values()),6)
            self.assertEqual(out["attempt_outcomes"]["PENDING"],1)
            self.assertEqual((root/c.LOCK_NAME).stat().st_ino,inode)

    @unittest.skipUnless(os.name=="posix","POSIX fixture path and mocked msvcrt protocol")
    def test_windows_byte_lock_mock_and_private_path_fail_closed(self):
        with TemporaryDirectory() as d:
            root=Path(d);p=root/"mock.lock";fd=os.open(p,os.O_CREAT|os.O_RDWR,0o600)
            calls=[]
            fake=SimpleNamespace(LK_NBLCK=2,locking=lambda f,m,n:calls.append((f,m,n,os.lseek(f,0,os.SEEK_CUR))))
            try:
                with patch.dict(sys.modules,{"msvcrt":fake}):c._windows_lock(fd)
                self.assertEqual(calls,[(fd,2,1,0)]);self.assertEqual(p.read_bytes(),b"\0")
                def blocked(*_):raise OSError("synthetic")
                with patch.dict(sys.modules,{"msvcrt":SimpleNamespace(LK_NBLCK=2,locking=blocked)}):
                    with self.assertRaisesRegex(RuntimeError,"ALREADY_RUNNING_OR_LOCK_UNAVAILABLE"):c._windows_lock(fd)
            finally:os.close(fd)
            link=root/"link";link.symlink_to(root,target_is_directory=True)
            with self.assertRaises(PermissionError):c._private_root(link,fixture=True)
            for name in ("Library","public","Pages","OneDrive","backups"):
                folder=root/name;folder.mkdir(mode=0o700)
                with self.assertRaises(PermissionError):c._private_root(folder,fixture=True)
            repo=root/"repo";repo.mkdir(mode=0o700);(repo/".git").mkdir();(repo/".git"/"HEAD").touch()
            with self.assertRaises(PermissionError):c._private_root(repo,fixture=True)

    def test_wrong_lane_or_unrelated_db_never_mutated(self):
        with TemporaryDirectory() as d:
            root=Path(d);self.run_fixture(root)
            before=(root/c.DB_NAME).read_bytes()
            with c._lock(root,fixture=True):
                with self.assertRaisesRegex(PermissionError,"SYNTHETIC_REAL_LANE_MIX_REFUSED"):
                    with c._db(root,c.LANE_LOCAL):self.fail("wrong lane opened")
            self.assertEqual(before,(root/c.DB_NAME).read_bytes())
        with TemporaryDirectory() as d:
            root=Path(d);p=root/c.DB_NAME
            fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
            with closing(sqlite3.connect(p)) as db:db.execute("create table unrelated(x)");db.commit()
            before=p.read_bytes()
            with self.assertRaisesRegex(ValueError,"PRIVATE_DB_SCHEMA_IDENTITY_BLOCKED"):
                self.run_fixture(root)
            self.assertEqual(before,p.read_bytes())


if __name__=="__main__":unittest.main()
