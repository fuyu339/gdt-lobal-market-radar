"""Checkpointed component evidence cannot imply a monolithic full pass."""
import json,tempfile,unittest
from pathlib import Path
from scripts.strict_regression_shards import digest,stable,strict_summary,verify_checkpoint

def log():
    return b"""test_one (test_toy.TestToy.test_one) ... ok
test_two (test_toy.TestToy.test_two) ... ok

----------------------------------------------------------------------
Ran 2 tests in 0.001s

OK
SQLITE_CONNECTIONS_OPENED=1
SQLITE_CONNECTIONS_EXPLICITLY_CLOSED=1
SQLITE_CONNECTIONS_NOT_EXPLICITLY_CLOSED=0
UNRAISABLE_EXCEPTIONS=0
UNITTEST_SUCCESS=True
"""
class StrictShardEvidence(unittest.TestCase):
    def test_exact_and_tampered_log(self):
        x=strict_summary(log());self.assertEqual(x["test_ids"],["test_toy.TestToy.test_one","test_toy.TestToy.test_two"])
        for bad in (log().replace(b"SQLITE_CONNECTIONS_EXPLICITLY_CLOSED=1",b"SQLITE_CONNECTIONS_EXPLICITLY_CLOSED=0"),log().replace(b"test_two (test_toy.TestToy.test_two) ... ok",b""),log()+b"UNITTEST_SUCCESS=True\n",log().replace(b"OK\n",b"OK (skipped=1)\n")):
            with self.assertRaises(ValueError):strict_summary(bad)
    def test_no_checkpoint_overstatement_and_tamper(self):
        doc={"plan_sha256":"p","source":{"head":"h"},"test_count":2,"shards":[{"shard_id":0,"test_ids":["test_toy.TestToy.test_one","test_toy.TestToy.test_two"]}]}
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);a=verify_checkpoint(p,doc)
            self.assertEqual(a["status"],"INCOMPLETE_SHARDED_COMPONENT_COVERAGE");self.assertEqual(a["verified_tests"],0)
            l=log();r={"status":"SHARD_COMPONENT_STRICT_PASS","plan_sha256":"p","source":{"head":"h"},"shard_id":0,"exit":0,"audit":strict_summary(l),"log_sha256":digest(l)}
            r["receipt_sha256"]=digest(stable(r))
            (p/"shard-000.txt").write_bytes(l);(p/"shard-000.json").write_bytes(stable(r))
            a=verify_checkpoint(p,doc);self.assertEqual(a["status"],"ALL_SHARDED_COMPONENTS_PASS_NOT_MONOLITHIC");self.assertFalse(a["monolithic_full_equivalence"])
            (p/"shard-000.txt").write_bytes(l.replace(b"0.001s",b"0.002s"))
            self.assertEqual(verify_checkpoint(p,doc)["shards"][0]["status"],"INVALID")
            r["source"]={"head":"other"};r.pop("receipt_sha256");r["receipt_sha256"]=digest(stable(r));(p/"shard-000.txt").write_bytes(l);(p/"shard-000.json").write_bytes(stable(r))
            self.assertEqual(verify_checkpoint(p,doc)["shards"][0]["status"],"INVALID")
if __name__=="__main__":unittest.main()
