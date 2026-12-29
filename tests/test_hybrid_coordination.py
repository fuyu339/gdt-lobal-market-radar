"""Pure metadata and temporary single-host coordination tests; no external I/O."""
import concurrent.futures
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path

from src.production.publication import PublicExport, _hash
from src.research_simplified import hybrid_coordination as c

A = "a"*64
B = "b"*64
NOW = datetime(2026, 1, 3, tzinfo=timezone.utc)
def at(seconds=0): return (NOW+timedelta(seconds=seconds)).isoformat()

def state(attempts=()):
    return c.initialize(owner="cloud", at=at(), rolling_attempts=attempts,
                        independently_verified_ledger_sha=A, public_head=None,
                        independently_verified_public_head_sha=B)

def begin(s, actor="cloud", run="slot-01", seconds=0):
    return c.begin(s, actor=actor, run_id=run, at=at(seconds))

def export(day, source_day=None):
    def stamp(d): return datetime(2026, 1, d, tzinfo=timezone.utc).isoformat()
    result = {"status":"UNKNOWN"} if source_day is None else {
        "status":"COMPUTED", "provenance":{"source_as_of":stamp(source_day)}}
    p = {"schema_version":"v4.2-public-derived-1", "as_of":stamp(day),
         "asset_rows":[{"instrument_id":"SYNTHETIC", "market":result,
                        "reference":{"status":"UNKNOWN"}}]}
    return PublicExport(p,_hash(p))

class CoordinationTests(unittest.TestCase):
    def test_owner_and_duplicate_run(self):
        s = begin(state())
        with self.assertRaisesRegex(ValueError,"WRONG_OWNER"): begin(s,"mac")
        with self.assertRaisesRegex(ValueError,"ALREADY_ACTIVE"): begin(s,run="slot-other")
        s = c.finish(s,actor="cloud",run_id="slot-01",at=at(1))
        with self.assertRaisesRegex(ValueError,"DUPLICATE_RUN"): begin(s,seconds=2)

    def test_credits_minute_expiry_and_clock(self):
        s = begin(state())
        s = c.reserve(s, actor="cloud",run_id="slot-01",credits=7,at=at())
        with self.assertRaisesRegex(ValueError,"MINUTE_BUDGET"):
            c.reserve(s,actor="cloud",run_id="slot-01",credits=1,at=at(59))
        s = c.reserve(s,actor="cloud",run_id="slot-01",credits=1,at=at(60))
        with self.assertRaisesRegex(ValueError,"CLOCK_REVERSED"):
            c.reserve(s,actor="cloud",run_id="slot-01",credits=1,at=at(59))

    def test_rolling_cap_and_wrong_run(self):
        s = begin(state([{"at":at(-3600), "credits":789}]))
        s = c.reserve(s,actor="cloud",run_id="slot-01",credits=1,at=at())
        with self.assertRaisesRegex(ValueError,"ROLLING_BUDGET"):
            c.reserve(s,actor="cloud",run_id="slot-01",credits=1,at=at(60))
        with self.assertRaisesRegex(ValueError,"WRONG_RUN"):
            c.reserve(s,actor="cloud",run_id="other",credits=1,at=at(60))
        s = c.reserve(s,actor="cloud",run_id="slot-01",credits=7,at=at(82800))
        self.assertEqual(sum(x["credits"] for x in s["attempts"]),8)

    def test_explicit_handoff_accounts_untracked_credits(self):
        s = begin(state())
        args=dict(actor="cloud",new_owner="mac",at=at(61),stopped_job_proof_sha=A,
                  verified_usage_proof_sha=B,unaccounted_rolling_credits=2)
        with self.assertRaisesRegex(ValueError,"HANDOFF_BUSY"): c.handoff(s,**args)
        s=c.finish(s,actor="cloud",run_id="slot-01",at=at(60))
        with self.assertRaisesRegex(ValueError,"USAGE_UNKNOWN"):
            c.handoff(s,**(args|{"unaccounted_rolling_credits":None}))
        s=c.handoff(s,**args); s=begin(s,"mac","slot-02",61)
        with self.assertRaisesRegex(ValueError,"MINUTE_BUDGET"):
            c.reserve(s,actor="mac",run_id="slot-02",credits=6,at=at(61))
        with self.assertRaisesRegex(ValueError,"WRONG_OWNER"): begin(s,"cloud",seconds=62)

    def test_publication_pending_blocks_handoff_and_unknown_watermark(self):
        s=begin(state())
        a=export(1,1); b=export(2); regressed=export(3,1)
        def claim(s, old, new): return c.claim_publication(s,actor="cloud",run_id="slot-01",at=at(),
                            verified_previous=old,verified_candidate=new,actual_public_head_receipt_sha=A)
        def confirm(s,x): return c.confirm_publication(s,actor="cloud",run_id="slot-01",at=at(),
                           verified_external_head_sha=x.content_sha256,
                           independently_verified_delivery_receipt_sha=B)
        s, decision=claim(s,None,a)
        self.assertIn("CLAIM",decision)
        with self.assertRaisesRegex(ValueError,"UNCERTAIN_PUBLICATION"):
            c.finish(s,actor="cloud",run_id="slot-01",at=at())
        with self.assertRaisesRegex(ValueError,"PUBLICATION_BUSY"): claim(s,None,a)
        with self.assertRaisesRegex(ValueError,"HEAD_UNPROVEN"): confirm(s,b)
        s=confirm(s,a)
        self.assertEqual(claim(s,a,a)[1],"DUPLICATE_DO_NOT_PUBLISH")
        s,_=claim(s,a,b); s=confirm(s,b)
        # Known source in first release survives an intervening UNKNOWN.
        self.assertEqual(s["public_head"]["source_high_water"]["SYNTHETIC:market"],at(-172800))
        # Use new cutoff but a source before the first known source.
        p=regressed.payload.copy()
        from copy import deepcopy
        p=deepcopy(p)
        p["asset_rows"][0]["market"]["provenance"]["source_as_of"]="2025-12-31T00:00:00+00:00"
        with self.assertRaisesRegex(ValueError,"WATERMARK_REGRESSION"):
            claim(s,b,PublicExport(p,_hash(p)))

    def test_actual_local_cas_exclusive_and_durable(self):
        with tempfile.TemporaryDirectory() as root:
            directory=Path(root).resolve()
            store=c.LocalCAS(directory)
            s, digest=store.compare_exchange(None,lambda old:state())
            def race(run_id):
                try:
                    store.compare_exchange(digest, lambda old:begin(old,run=run_id))
                    return "WON"
                except ValueError as e:
                    return str(e)
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
                result=list(executor.map(race,["one","two"]))
            self.assertEqual(sorted(result),["COORD_CAS_CONFLICT","WON"])
            reopened=c.LocalCAS(directory)
            current,token=reopened.read()
            self.assertEqual(token,c.digest(current))
            self.assertIn(current["active"]["run_id"],{"one","two"})
            self.assertEqual((directory/"state.json").stat().st_mode & 0o777,0o600)


    def test_reopened_cas_rejects_ambiguous_or_noncanonical_restored_bytes(self):
        with tempfile.TemporaryDirectory() as root:
            directory=Path(root).resolve()
            store=c.LocalCAS(directory)
            initial,digest=store.compare_exchange(None,lambda old:state())
            path=directory/"state.json"
            canonical=path.read_bytes()
            duplicate=canonical.replace(b'"owner":"cloud"',b'"owner":"mac","owner":"cloud"')
            self.assertNotEqual(duplicate,canonical)
            for corrupt,reason in ((duplicate,"COORD_STATE_DUPLICATE_KEY"),
                                   (canonical+b"\n","COORD_STATE_NONCANONICAL_BYTES"),
                                   (b'{"schema":"wrong"}',"COORD_STATE_SCHEMA")):
                path.write_bytes(corrupt)
                reopened=c.LocalCAS(directory)
                called=[]
                with self.assertRaisesRegex(ValueError,reason):
                    reopened.read()
                with self.assertRaisesRegex(ValueError,reason):
                    reopened.compare_exchange(digest,lambda old:called.append(old))
                self.assertEqual(called,[])
                self.assertEqual(path.read_bytes(),corrupt)
            path.write_bytes(canonical)
            self.assertEqual(c.LocalCAS(directory).read(),(initial,digest))
