import json,os,sqlite3,tempfile,unittest
from contextlib import closing
from dataclasses import replace
from datetime import datetime,timedelta,timezone
from pathlib import Path
from src.collectors.twelve_data_bounded import windows,Window
from src.collectors.twelve_private_custody import (CustodyGrant,persist_bounded_response,verify_private_store,delete_custody,DB_NAME)

class CustodySqlite(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="gdt-custody-test-")
        self.root=Path(self.tmp.name);self.root.chmod(0o700)
        self.now=datetime(2026,12,24,3,0,tzinfo=timezone.utc)
        self.g=CustodyGrant(str(self.root),"a"*64,"b"*64,"c"*64,"d"*64,"e"*64,"f"*64,self.now-timedelta(hours=1),self.now+timedelta(hours=1),
                           ("EUR/USD",),("1day","4h"),True,True)
        self.w=windows("EUR/USD","1day")[0]
    def tearDown(self):self.tmp.cleanup()
    def raw(self,values=None,meta=None):
        return json.dumps({"status":"ok","meta":meta or {"symbol":"EUR/USD","interval":"1day","exchange_timezone":"Australia/Sydney"},
            "values":values or [{"datetime":"2010-01-04","open":"1.120000","high":"1.130000","low":"1.110000","close":"1.125000"}]}).encode()
    def put(self,raw=None,grant=None,fixture=True,w=None):
        return persist_bounded_response(self.root,grant or self.g,w or self.w,raw or self.raw(),received_at=self.now,fixture=fixture)
    def test_reopen_same_and_revision(self):
        x=self.put();self.assertTrue(x["raw_body_retained"]);self.assertEqual(x["revision"],0)
        self.assertEqual(self.put()["status"],"UNCHANGED_NO_REVISION")
        y=self.put(self.raw([{"datetime":"2010-01-04","open":"1.12","high":"1.13","low":"1.11","close":"1.124"}]))
        self.assertEqual(y["revision"],1)
        check=verify_private_store(self.root,self.g,now=self.now,fixture=True)
        self.assertEqual((check["revision_count"],check["latest_rows"],check["raw_body_count"]),(2,1,2))
        self.assertFalse(check["formal_research"]);self.assertEqual((self.root/DB_NAME).stat().st_mode&0o777,0o600)
    def test_unknown_metadata_no_raw_body(self):
        x=self.put(self.raw(meta={"symbol":"EUR/USD","interval":"1day","unexpected":"TEST_DATA_NOT_CREDENTIAL"}))
        self.assertFalse(x["raw_body_retained"])
        self.assertEqual(verify_private_store(self.root,self.g,now=self.now,fixture=True)["raw_body_count"],0)
    def test_no_grant_fixture_leak_or_expired(self):
        for g,f in [(replace(self.g,private_persistence_approved=False),True),(self.g,False),
                    (replace(self.g,expires_at=self.now-timedelta(seconds=1)),True)]:
            with self.assertRaises(PermissionError):self.put(grant=g,fixture=f)
        self.assertFalse((self.root/DB_NAME).exists())
    def test_all_timestamps_first_m5(self):
        with self.assertRaisesRegex(ValueError,"DAILY_DATE_OUTSIDE"):
            self.put(self.raw([{"datetime":"2022-01-01","open":"BAD","high":"BAD","low":"BAD","close":"BAD"}]))
        self.assertFalse((self.root/DB_NAME).exists())
    def test_cross_scope_and_hardlinks(self):
        self.put()
        with self.assertRaises(PermissionError):verify_private_store(self.root,replace(self.g,scope_sha256="d"*64),now=self.now,fixture=True)
        alias=self.root/"alias"
        os.link(self.root/DB_NAME,alias)
        with self.assertRaises(PermissionError):verify_private_store(self.root,self.g,now=self.now,fixture=True)
        alias.unlink()
    def test_local_delete_requires_scope_and_remains_truthful(self):
        self.put()
        with self.assertRaises(PermissionError):delete_custody(self.root,scope_sha256="d"*64,approved_contract_deletion=True)
        with self.assertRaises(PermissionError):delete_custody(self.root,scope_sha256="a"*64)
        d=delete_custody(self.root,scope_sha256="a"*64,approved_contract_deletion=True)
        self.assertTrue(d["all_local_DB_paths_absent"]);self.assertFalse(d["physical_backend_erasure_verified"])
        self.assertFalse((self.root/DB_NAME).exists())
    def test_reopen_tampering_rejected(self):
        self.put()
        with closing(sqlite3.connect(self.root/DB_NAME)) as c:
            c.execute("UPDATE bars SET c='9.99'");c.commit()
        with self.assertRaisesRegex(ValueError,"DIGEST_MISMATCH"):verify_private_store(self.root,self.g,now=self.now,fixture=True)
    def test_scope_not_new_prices(self):
        with self.assertRaises(PermissionError):self.put(w=Window("XAU/USD","1day","2010-01-01","2021-12-30",None))
        self.assertFalse((self.root/DB_NAME).exists())
