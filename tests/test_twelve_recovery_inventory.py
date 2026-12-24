import json,tempfile,unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from src.collectors.twelve_data_bounded import windows
from src.collectors.twelve_private_custody import CustodyGrant,persist_bounded_response
from src.collectors.twelve_recovery_inventory import reconcile
class RecoveryInventory(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);n=datetime.now(timezone.utc)
  self.g=CustodyGrant(str(self.root),"1"*64,"2"*64,"3"*64,"4"*64,"5"*64,"6"*64,n-timedelta(hours=1),n+timedelta(hours=1),("EUR/USD",),("1day",),True,True)
  self.w=windows("EUR/USD","1day")[0];self.n=n
  self.raw=json.dumps({"status":"ok","meta":{"symbol":"EUR/USD","interval":"1day"},"values":[{"datetime":"2010-01-04","open":"1.1","high":"1.2","low":"1.0","close":"1.15"}]}).encode()
  p=persist_bounded_response(self.root,self.g,self.w,self.raw,received_at=n,fixture=True)
  import hashlib
  self.r={"M5":"LOCKED","formal_OHLC":False,"private_DB_sha256":hashlib.sha256((self.root/"twelve-custody.sqlite").read_bytes()).hexdigest(),"quality":[{"symbol":"EUR/USD","interval":"1day","planned_start":self.w.start_date,"planned_end":self.w.end_date,"raw_body_sha256":p["source_body_sha256"],"private_custody":p}]}
 def tearDown(self):self.tmp.cleanup()
 def test_exact(self):
  a=reconcile(self.r,self.root);self.assertTrue(a["exact_original_DB_bytes"]);self.assertEqual(a["exact_source_windows"],1);self.assertFalse(a["formal_OHLC"])
 def test_absent(self):
  a=reconcile(self.r,self.root/"missing");self.assertEqual(a["status"],"PRIVATE_STORE_ABSENT_REFETCH_ONLY_IF_AUTHORIZED")
  self.assertFalse(a["exact_original_DB_bytes"])
 def test_wrong_id_and_hash(self):
  self.r["quality"][0]["private_custody"]["window_id"]="0"*64
  with self.assertRaisesRegex(ValueError,"WINDOW_ID_MISMATCH"):reconcile(self.r,self.root)
 def test_repeated_identical_receipt_still_binds_recovery_and_skip(self):
  from src.collectors.twelve_recovery_inventory import recovery_request_plan
  p=persist_bounded_response(self.root,self.g,self.w,self.raw,received_at=self.n,fixture=True)
  self.assertEqual(p["status"],"UNCHANGED_NO_REVISION")
  self.assertEqual(p["source_body_sha256"],self.r["quality"][0]["raw_body_sha256"])
  self.r["quality"][0]["private_custody"]=p
  r=recovery_request_plan(self.r,self.root)
  self.assertEqual(r["source_request_count"],0);self.assertEqual(len(r["reused"]),1)
  self.assertFalse(r["formal_OHLC"]);self.assertEqual(r["network"],"NOT_RUN")
 def test_absent_exact_plan_bound_to_old_digest_and_no_network(self):
  from src.collectors.twelve_recovery_inventory import recovery_request_plan
  r=recovery_request_plan(self.r,self.root/"missing")
  self.assertEqual(r["source_request_count"],1)
  q=r["requests"][0];self.assertEqual(q["parameters"],self.w.parameters())
  self.assertEqual(q["old_source_body_sha256"],self.r["quality"][0]["raw_body_sha256"])
  self.assertTrue(r["requires_current_authorization"]);self.assertEqual(r["M5"],"LOCKED")
  self.assertEqual(r,recovery_request_plan(self.r,self.root/"missing"))
 def test_normalized_only_reacquire_or_reuse_explicitly(self):
  import sqlite3
  from contextlib import closing
  from src.collectors.twelve_recovery_inventory import recovery_request_plan
  with closing(sqlite3.connect(self.root/"twelve-custody.sqlite")) as c:
   c.execute("UPDATE pages SET raw_source_body=NULL");c.commit()
  exact=recovery_request_plan(self.r,self.root);norm=recovery_request_plan(self.r,self.root,require_original_raw=False)
  self.assertEqual(exact["source_request_count"],1);self.assertEqual(exact["requests"][0]["recovery"],"NORMALIZED_ROWS_ONLY")
  self.assertEqual(norm["source_request_count"],0);self.assertEqual(norm["reused"][0]["recovery"],"NORMALIZED_ROWS_ONLY")
  self.assertFalse(norm["exact_original_DB_bytes"]);self.assertFalse(norm["formal_research"])
 def test_corrupt_unchanged_is_not_restorable(self):
  import sqlite3
  from contextlib import closing
  with closing(sqlite3.connect(self.root/"twelve-custody.sqlite")) as c:
   c.execute("UPDATE bars SET c='1.16'");c.commit()
  with self.assertRaisesRegex(ValueError,"CUSTODY_REOPEN_DIGEST_MISMATCH"):
   persist_bounded_response(self.root,self.g,self.w,self.raw,received_at=self.n,fixture=True)
