"""Synthetic only; never calls the provider or reads real credentials."""
from dataclasses import replace,asdict
from datetime import datetime,timezone,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import os
import json
import subprocess
import sys
import select
from unittest.mock import patch
from src.collectors.twelve_data_transport import Scope,HttpTransport,FixtureTransport,collect_private,purge_private_source,_quota,_fixture_request_geometry,_private_location,_NoRedirect,_sha,_account_lock
from src.collectors.twelve_data_bounded import windows

NOW=datetime(2026,1,1,tzinfo=timezone.utc)
A="a"*64
def scope():
    return Scope(A,"b"*64,"c"*64,("EUR/USD","GBP/USD"),("1day","1h","4h"),NOW+timedelta(days=1),
                 True,True,True,True,True,True,True,output_clock_contract_sha256="d"*64,output_clock_verified=True)
def raw(w,close="100"):
    return {"status":"ok","meta":{"symbol":w.symbol,"interval":w.interval,"exchange_timezone":"Australia/Sydney"},"values":[{"datetime":w.start_date,"open":"100","high":"105","low":"95","close":close}]}

def fixture(symbol,interval,gen=raw):
    return FixtureTransport(json.dumps({_sha(asdict(w)):{"kind":"OK","response":gen(w)} for w in windows(symbol,interval)}).encode())

def entries(*items):
    return FixtureTransport(json.dumps({_sha(asdict(w)):r for w,r in items}).encode())

def disk_payloads(directory):
    return [json.loads(p.read_bytes())["payload"] for p in Path(directory).glob("*.json")]


class TwelveTransportTests(unittest.TestCase):
    def test_default_scope_and_locked_window(self):
        w=windows("EUR/USD","1h")[0]
        with self.assertRaises(PermissionError):HttpTransport().fetch(w,scope=scope(),now=NOW)
        with self.assertRaises(PermissionError):replace(scope(),license_verified=False).check(w,NOW,fixture=True)
        with self.assertRaises(PermissionError):replace(scope(),allow_publication=True).check(w,NOW,fixture=True)
        with self.assertRaises(PermissionError):replace(scope(),output_clock_verified=False).check(w,NOW,fixture=True)
        with self.assertRaises(PermissionError):scope().check(w,NOW+timedelta(days=2),fixture=True)
        with TemporaryDirectory() as d:
            with self.assertRaises(PermissionError):collect_private("EUR/USD","1h",checkpoint_dir=d,scope=scope())
            self.assertEqual(list(Path(d).iterdir()),[])
    def test_resume_revision_and_private_delete(self):
        with TemporaryDirectory() as d:
            def run(f,refresh=False):
                return collect_private("EUR/USD","1day",checkpoint_dir=d,scope=scope(),transport=fixture("EUR/USD","1day",f) if not isinstance(f,FixtureTransport) else f,clock=lambda:NOW,fixture=True,refresh=refresh)
            first=run(raw)
            self.assertFalse(first["formal_OHLC"]);self.assertFalse(first["public_report_permission"]);self.assertEqual(first["daily_close"],"SOURCE_NATIVE_NOT_VERIFIED_NY17")
            resumed=run(FixtureTransport(b"{}"))
            self.assertEqual(first,resumed)
            same=run(raw,True);self.assertEqual(same["revisions"],first["revisions"])
            rev=run(lambda w:raw(w,"101"),True);self.assertEqual(rev["revisions"],first["revisions"]+1)
            with self.assertRaises(PermissionError):purge_private_source(d,account_entitlement_sha256=A,fixture=True)
            gone=purge_private_source(d,account_entitlement_sha256=A,fixture=True,approved_contract_deletion=True)
            self.assertGreater(gone["count"],0);self.assertEqual([p.suffix for p in Path(d).iterdir()],[".lock"])
    def test_all_timestamps_then_geometry_and_quota_across_symbols(self):
        with TemporaryDirectory() as d:
            def run(sym,interval,f,refresh=False):
                return collect_private(sym,interval,checkpoint_dir=d,scope=scope(),transport=fixture(sym,interval,f),clock=lambda:NOW,fixture=True,refresh=refresh)
            def bad(w):
                r=raw(w,"INVALID");r["values"].append({**r["values"][0],"datetime":"2022-01-02"});return r
            with self.assertRaisesRegex(ValueError,"DAILY_DATE_OUTSIDE"):run("EUR/USD","1day",bad)
            for i in range(6):run("EUR/USD","1day",raw,True)
            with self.assertRaisesRegex(RuntimeError,"LOCAL_RESERVED_QUOTA_STOP"):run("GBP/USD","1day",raw)
    def test_conflicting_intraday_output_timezone_blocks_prior_to_ohlc(self):
        with TemporaryDirectory() as d:
            def bad(w):
                r=raw(w,"INVALID");r["meta"]["timezone"]="America/New_York";return r
            with self.assertRaisesRegex(ValueError,"INTRADAY_OUTPUT_CLOCK_CONFLICT"):
                collect_private("EUR/USD","1h",checkpoint_dir=d,scope=scope(),transport=fixture("EUR/USD","1h",bad),clock=lambda:NOW,fixture=True)
    def test_failed_windows_charge_quota_stop_and_resume_independent_process(self):
        ws=windows("EUR/USD","1h")
        # Four independent synthetic scenarios: first page succeeds, next
        # fails; no later requests until explicitly resumed. Sensitive-looking
        # synthetic response marker must never appear in persisted checkpoint.
        kinds={"HTTP_429":"SOURCE_QUOTA_STOP","NETWORK_FAILURE":"SOURCE_TRANSPORT_BLOCKED",
               "INVALID_CREDENTIAL":"SAFE_BINDING_VALUE_UNAVAILABLE","REDIRECT":"SOURCE_REDIRECT_BLOCKED"}
        marker="SYNTHETIC_ERROR_BODY_NO_RAW_LOG"
        for kind,code in kinds.items():
            with self.subTest(kind=kind),TemporaryDirectory() as d:
                failed=entries((ws[0],{"kind":"OK","response":raw(ws[0])}),
                               (ws[1],{"kind":kind,"response":marker,"redirect":"https://example.invalid/"+marker}))
                with self.assertRaisesRegex(RuntimeError,code) as ex:
                    collect_private("EUR/USD","1h",checkpoint_dir=d,scope=scope(),transport=failed,clock=lambda:NOW,fixture=True)
                self.assertNotIn(marker,str(ex.exception))
                p=disk_payloads(d);ledger=next(x for x in p if "attempts" in x);state=next(x for x in p if "windows" in x)
                self.assertEqual(len(ledger["attempts"]),2);self.assertEqual(list(state["windows"]),["0"])
                self.assertFalse(any(marker.encode() in f.read_bytes() for f in Path(d).glob("*.json")))
                follow=entries(*[(w,{"kind":"OK","response":raw(w)}) for w in ws[1:]])
                # New actual Python process for one scenario; other scenarios
                # use new inert fixture objects and reread the disk checkpoint.
                if kind=="NETWORK_FAILURE":
                    child="""import json,sys
from datetime import datetime,timezone,timedelta
from src.collectors.twelve_data_transport import Scope,FixtureTransport,collect_private
now=datetime(2026,1,1,tzinfo=timezone.utc)
s=Scope("a"*64,"b"*64,"c"*64,("EUR/USD","GBP/USD"),("1day","1h","4h"),now+timedelta(days=1),True,True,True,True,True,True,True,output_clock_contract_sha256="d"*64,output_clock_verified=True)
r=collect_private("EUR/USD","1h",checkpoint_dir=sys.argv[1],scope=s,transport=FixtureTransport(sys.stdin.buffer.read()),clock=lambda:now,fixture=True)
print(json.dumps(r))"""
                    proc=subprocess.run([sys.executable,"-c",child,d],input=follow.payload,capture_output=True,check=True)
                    result=json.loads(proc.stdout)
                    self.assertNotIn(marker.encode(),proc.stderr)
                else:
                    result=collect_private("EUR/USD","1h",checkpoint_dir=d,scope=scope(),transport=follow,clock=lambda:NOW,fixture=True)
                self.assertEqual(result["windows"],len(ws));self.assertEqual(result["revisions"],len(ws))
                p=disk_payloads(d);ledger=next(x for x in p if "attempts" in x);state=next(x for x in p if "windows" in x)
                self.assertEqual(len(ledger["attempts"]),len(ws)+1)
                self.assertEqual(len(state["windows"]["0"]),1)

    @unittest.skipUnless(os.name=="posix","Actual POSIX flock/process-kill fixture")
    def test_actual_sigkill_releases_persistent_lock_and_resumes_exact_window(self):
        ws=windows("EUR/USD","1h")
        with TemporaryDirectory() as d:
            # Test-only child intercepts *inert fixture* processing after the
            # second attempt has been committed. No real transport available.
            child="""import json,sys,time
from datetime import datetime,timezone,timedelta
import src.collectors.twelve_data_transport as t
now=datetime(2026,1,1,tzinfo=timezone.utc)
s=t.Scope("a"*64,"b"*64,"c"*64,("EUR/USD","GBP/USD"),("1day","1h","4h"),now+timedelta(days=1),True,True,True,True,True,True,True,output_clock_contract_sha256="d"*64,output_clock_verified=True)
f=t.FixtureTransport(sys.argv[2].encode())
original=t._fixture_fetch
calls=0
def stall(fixture,window):
    global calls
    calls+=1
    if calls==2:
        print("SECOND_ATTEMPT_DURABLE",flush=True)
        time.sleep(60)
    return original(fixture,window)
t._fixture_fetch=stall
t.collect_private("EUR/USD","1h",checkpoint_dir=sys.argv[1],scope=s,transport=f,clock=lambda:now,fixture=True)"""
            payload=fixture("EUR/USD","1h")
            proc=subprocess.Popen([sys.executable,"-c",child,d,payload.payload.decode()],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            try:
                available,_,_=select.select([proc.stdout],[],[],10)
                self.assertTrue(available,"child fixture did not reach checkpoint")
                self.assertEqual(proc.stdout.readline(),b"SECOND_ATTEMPT_DURABLE\n")
                lock=next(Path(d).glob("*.lock"));inode=lock.stat().st_ino
                with self.assertRaisesRegex(RuntimeError,"PRIVATE_CHECKPOINT_ALREADY_RUNNING"):
                    collect_private("EUR/USD","1h",checkpoint_dir=d,scope=scope(),transport=payload,clock=lambda:NOW,fixture=True)
                proc.kill();proc.communicate(timeout=5)
                self.assertLess(proc.returncode,0)
            finally:
                if proc.poll() is None:proc.kill();proc.communicate(timeout=5)
            p=disk_payloads(d);ledger=next(x for x in p if "attempts" in x);state=next(x for x in p if "windows" in x)
            self.assertEqual(len(ledger["attempts"]),2);self.assertEqual(list(state["windows"]),["0"])
            self.assertEqual(lock.stat().st_ino,inode)
            resumed=collect_private("EUR/USD","1h",checkpoint_dir=d,scope=scope(),transport=entries(*[(w,{"kind":"OK","response":raw(w)}) for w in ws[1:]]),clock=lambda:NOW,fixture=True)
            self.assertEqual(resumed["windows"],len(ws));self.assertEqual(resumed["revisions"],len(ws))
            self.assertEqual(lock.stat().st_ino,inode)
            p=disk_payloads(d);ledger=next(x for x in p if "attempts" in x)
            self.assertEqual(len(ledger["attempts"]),len(ws)+1)

    @unittest.skipUnless(os.name=="posix","POSIX lock mode/symlink fixture")
    def test_lock_unsupported_symlink_or_unsafe_mode_fail_closed(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"persistent.lock"
            with patch("src.collectors.twelve_data_transport.fcntl",None):
                with self.assertRaisesRegex(PermissionError,"LOCK_UNSUPPORTED"):_account_lock(p)
            self.assertFalse(p.exists())
            real=Path(d)/"real";real.touch(mode=0o600)
            p.symlink_to(real)
            with self.assertRaisesRegex(PermissionError,"LOCK_OPEN_REFUSED"):_account_lock(p)
            p.unlink();p.touch(mode=0o644)
            with self.assertRaisesRegex(PermissionError,"LOCK_ACCESS_UNSAFE"):_account_lock(p)

    def test_malformed_timestamp_and_price_sanitized_and_scope_expiry_no_attempt(self):
        with TemporaryDirectory() as d:
            marker="SYNTHETIC_UNEXPECTED_SOURCE_VALUE_NO_LOG"
            w=windows("EUR/USD","1day")[0]
            malformed=raw(w);malformed["values"][0]["datetime"]=marker
            with self.assertRaisesRegex(ValueError,"^SOURCE_RESPONSE_QA_INVALID$") as ex:
                collect_private("EUR/USD","1day",checkpoint_dir=d,scope=scope(),transport=entries((w,{"kind":"OK","response":malformed})),clock=lambda:NOW,fixture=True)
            self.assertNotIn(marker,str(ex.exception))
            self.assertFalse(any(marker.encode() in f.read_bytes() for f in Path(d).glob("*.json")))
            before=disk_payloads(d)
            for invalid,clock in ((replace(scope(),secret_binding_verified=False),NOW),(scope(),NOW+timedelta(days=2))):
                with self.assertRaises(PermissionError):
                    collect_private("EUR/USD","1day",checkpoint_dir=d,scope=invalid,transport=fixture("EUR/USD","1day"),clock=lambda:clock,fixture=True)
                self.assertEqual(disk_payloads(d),before)

    def test_rolling_daily_reserve_and_no_automatic_retry(self):
        s={"attempts":[(NOW-timedelta(seconds=100*i+100)).isoformat() for i in range(789,-1,-1)]}
        with self.assertRaisesRegex(RuntimeError,"LOCAL_RESERVED_QUOTA_STOP"):_quota(s,NOW)
        with self.assertRaisesRegex(ValueError,"CHECKPOINT_CLOCK_REVERSED"):_quota({"attempts":[(NOW+timedelta(seconds=1)).isoformat()]},NOW)
    def test_fixture_request_header_no_key_query_and_no_redirect_fallback(self):
        w=windows("EUR/USD","1day")[0]
        r=_fixture_request_geometry(w)
        self.assertEqual(r["network"],"NOT_RUN")
        self.assertTrue(r["url"].startswith("https://api.twelvedata.com/time_series?"))
        self.assertIn("start_date=",r["url"]);self.assertNotIn("SYNTHETIC_FIXTURE",r["url"])
        self.assertEqual(r["headers"]["Authorization"],"apikey SYNTHETIC_FIXTURE_ONLY")
        self.assertFalse(r["redirect_allowed"])
        self.assertIsNone(_NoRedirect().redirect_request(None,None,None,None,None,None))

    def test_forged_all_true_activation_never_calls_getter_or_creates_private_files(self):
        w=windows("EUR/USD","1day")[0]
        with TemporaryDirectory() as d:
            forged=replace(scope(),user_authorization_sha256="e"*64,user_authorized=True,
                no_training_sha256="f"*64,ai_service_no_training_verified=True,
                retention_control_sha256="1"*64,retention_control_verified=True,
                platform_network_binding_sha256="2"*64,platform_network_binding_verified=True,
                secret_bound_https_origin="https://api.twelvedata.com",private_output_root=d)
            # Scope representation alone is not runnable authority. Real
            # binding explicitly unimplemented regardless of these fields.
            forged.check(w,NOW)
            getter=lambda:self.fail("secret getter touched")
            t=HttpTransport(enable=True,secret_getter=getter)
            self.assertFalse(t.enabled)
            with self.assertRaisesRegex(PermissionError,"PLATFORM_DOMAIN_BOUND_TRANSPORT_NOT_IMPLEMENTED"):
                t.fetch(w,scope=forged,now=NOW)
            with self.assertRaisesRegex(PermissionError,"PLATFORM_DOMAIN_BOUND_TRANSPORT_NOT_IMPLEMENTED"):
                collect_private("EUR/USD","1day",checkpoint_dir=d,scope=forged,transport=t)
            with self.assertRaisesRegex(PermissionError,"REAL_RETENTION_DELETION_BINDING_NOT_IMPLEMENTED"):
                purge_private_source(d,account_entitlement_sha256=A,approved_contract_deletion=True,scope=forged)
            with self.assertRaisesRegex(ValueError,"INERT_JSON_FIXTURE_REQUIRED"):
                collect_private("EUR/USD","1day",checkpoint_dir=d,scope=scope(),transport=getter,fixture=True)
            self.assertEqual(list(Path(d).iterdir()),[])
            for field in ("user_authorized","ai_service_no_training_verified","retention_control_verified","platform_network_binding_verified"):
                with self.assertRaises(PermissionError):
                    replace(forged,**{field:False}).check(w,NOW)
            with self.assertRaises(PermissionError):replace(forged,secret_bound_https_origin="https://example.invalid").check(w,NOW)
            with self.assertRaises(PermissionError):scope().check(w,NOW)

    @unittest.skipIf(os.name=="nt","POSIX permission/symlink fixtures")
    def test_private_location_rejects_symlink_ancestry_git_pages_and_unsafe_mode(self):
        with TemporaryDirectory() as d:
            base=Path(d)
            real=base/"real";real.mkdir(mode=0o700)
            link=base/"link";link.symlink_to(real,target_is_directory=True)
            with self.assertRaisesRegex(ValueError,"SYMLINK_ANCESTRY"):
                _private_location(link/"child",fixture=True)
            repo=base/"repo";repo.mkdir();(repo/".git").mkdir();(repo/".git"/"HEAD").write_text("synthetic")
            with self.assertRaisesRegex(ValueError,"GIT_WORKTREE"):
                _private_location(repo/"private",fixture=True)
            linked=base/"linked";linked.mkdir();(linked/".git").write_text("gitdir: /synthetic")
            with self.assertRaisesRegex(ValueError,"GIT_WORKTREE"):
                _private_location(linked/"private",fixture=True)
            pages=base/"pages";pages.mkdir()
            with self.assertRaisesRegex(ValueError,"PAGES_OR_PUBLIC"):
                _private_location(pages/"private",fixture=True)
            for name in ("Library","backups","reports","public"):
                folder=base/name;folder.mkdir()
                with self.assertRaisesRegex(ValueError,"PAGES_OR_PUBLIC"):
                    _private_location(folder/"raw-data",fixture=True)
            website=base/"website";website.mkdir();(website/".nojekyll").touch()
            with self.assertRaisesRegex(ValueError,"PAGES_OR_PUBLIC"):
                _private_location(website/"private",fixture=True)
            scratch=base/"scratch";scratch.mkdir();(scratch/".git").mkdir()
            self.assertTrue(_private_location(scratch/"isolated",fixture=True).is_dir())
            unsafe=base/"unsafe";unsafe.mkdir(mode=0o755)
            with self.assertRaisesRegex(PermissionError,"DIRECTORY_ACCESS_UNSAFE"):
                _private_location(unsafe,fixture=True)
            with self.assertRaisesRegex(PermissionError,"VERIFIED_PRIVATE_OUTPUT_ROOT"):
                _private_location(real)
            approved=replace(scope(),retention_control_sha256="1"*64,retention_control_verified=True,private_output_root=str(real))
            self.assertEqual(_private_location(real,scope=approved),real)
            with self.assertRaisesRegex(PermissionError,"VERIFIED_PRIVATE_OUTPUT_ROOT"):
                _private_location(base/"not-created",scope=approved)
            self.assertFalse((base/"not-created").exists())

if __name__=="__main__":unittest.main()
