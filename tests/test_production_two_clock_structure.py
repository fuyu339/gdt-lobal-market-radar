"""Isolated synthetic narrow structure time-contract tests, never market approval."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import pandas as pd
from test_production_formal_replay import fixture,reviews,CUT
from src.production.structure.formal_replay import inspect_formal_prefix,build_verified_snapshot
from src.production.structure.registry import ZoneRegistry

class TwoClockStructureTest(unittest.TestCase):
    def setUp(self):
        self.frames,self.asset=fixture()
        self.pub=CUT+pd.Timedelta(seconds=30)
        self.decision=CUT+pd.Timedelta(minutes=2)
        self.frames["D1"].loc[CUT,"published_at"]=self.pub
        self.frames["D1"].loc[CUT,"revision_published_at"]=self.pub
    def challenge(self,deadline=None):
        return inspect_formal_prefix(self.frames,self.asset,CUT,decision_at=deadline)
    def test_explicit_late_availability_not_assumed_and_preserve_old_modes(self):
        self.assertEqual(self.challenge()["status"],"BLOCKED")
        c=self.challenge(self.decision)
        self.assertEqual(c["status"],"AUDIT_REQUIRED")
        self.assertEqual(c["market_as_of"],CUT)
        self.assertEqual(c["decision_at"],self.decision)
        self.assertEqual(self.challenge(CUT-pd.Timedelta(seconds=1))["status"],"BLOCKED")
        self.assertEqual(self.challenge(pd.Timestamp.now(tz="UTC")+pd.Timedelta(days=1))["status"],"BLOCKED")
    def test_publication_revision_after_deadline_and_preclose_rejected(self):
        for field,value in (("published_at",self.decision+pd.Timedelta(seconds=1)),
                            ("revision_published_at",self.decision+pd.Timedelta(seconds=1)),
                            ("published_at",CUT-pd.Timedelta(seconds=1))):
            prior=self.frames["D1"].loc[CUT,field]
            self.frames["D1"].loc[CUT,field]=value
            self.assertEqual(self.challenge(self.decision)["status"],"BLOCKED")
            self.frames["D1"].loc[CUT,field]=prior
    def test_retrieval_known_before_decision_not_faked_if_present(self):
        for f in self.frames.values():f["retrieved_at"]=f["revision_published_at"]
        self.frames["D1"].loc[CUT,"retrieved_at"]=self.decision+pd.Timedelta(seconds=1)
        self.assertEqual(self.challenge(self.decision)["status"],"BLOCKED")
        self.frames["D1"].loc[CUT,"retrieved_at"]=self.pub-pd.Timedelta(seconds=1)
        self.assertEqual(self.challenge(self.decision)["status"],"BLOCKED")
        self.frames["D1"].loc[CUT,"retrieved_at"]=self.decision
        self.assertEqual(self.challenge(self.decision)["status"],"AUDIT_REQUIRED")
    def test_explicit_clock_receipt_and_actual_registry_no_backdate(self):
        c=self.challenge(self.decision);opts=reviews(c)
        with TemporaryDirectory() as d, ZoneRegistry(Path(d)/"synthetic.sqlite") as reg:
            def build(options):
                return build_verified_snapshot(self.frames,self.asset,"TWO-CLOCK-SYNTH",CUT,"D1",registry=reg,
                    decision_at=self.decision,verified_at=pd.Timestamp.now(tz="UTC"),**options)
            unbound=build(opts)
            self.assertFalse(unbound.structure_verified)
            self.assertTrue(any("DECISION_AVAILABILITY_PROOF_MISSING" in r for r in unbound.reasons))
            opts["chronology_reviews"]=tuple(replace(r,decision_at=self.decision,availability_sha256=c["availability_digests"][r.timeframe]) for r in opts["chronology_reviews"])
            now=pd.Timestamp.now(tz="UTC")
            exact=build(opts)
            self.assertEqual(exact.status,"VERIFIED_HORIZONTAL_CASE")
            self.assertTrue(exact.proof_bound())
            self.assertGreaterEqual(exact.registry_known_at,now)
            self.assertFalse(replace(exact,decision_at=CUT).proof_bound())
            self.assertFalse(replace(exact,clock_scope="EXACT_CLOSE_DEFAULT").proof_bound())
            self.assertFalse(replace(exact,availability_digests={}).proof_bound())
            self.assertFalse(replace(exact,registry_known_at=self.decision).proof_bound())
            scope="formal-reviewed-prefix:TEST:TWO-CLOCK-SYNTH:"+CUT.isoformat()
            self.assertIsNone(reg.as_of(scope,self.decision))
            self.assertEqual(reg.as_of(scope,exact.registry_known_at)["batch_id"],exact.registry_batch_id)
            # Changed revision availability is within deadline but not the
            # independent receipt previously bound to the exact chronology.
            self.frames["D1"].loc[CUT,"revision_published_at"]=self.pub+pd.Timedelta(seconds=1)
            self.assertFalse(build(opts).structure_verified)
