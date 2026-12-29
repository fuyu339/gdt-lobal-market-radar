"""Actual-clock registry operations on explicitly synthetic narrow fixture only."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import pandas as pd

from src.production.structure.formal_replay import inspect_formal_prefix,build_verified_snapshot
from src.production.structure.registry import ZoneRegistry
from src.production.integration.pa_adapter import SnapshotClockEvidence
from src.production.integration.historical_inventory import catalog_from_verified_snapshot,authenticate_cutoff_catalog,VerifiedCalendar,authenticate_historical_catalogs
from src.production.integration.native_catalog_registry import (
    capture_current_native_catalog,read_native_catalog_observation,authenticate_native_historical_catalogs,
    native_catalog_scope,_cluster_material,_commitment,capture_latest_native_catalogs,
)
from test_production_formal_replay import fixture,reviews,CUT,VERIFIED


class NativeCatalogRegistryTests(unittest.TestCase):
    def test_actual_current_capture_and_nonbackdated_native_scope(self):
        f,a=fixture()
        # Explicit captured tick metadata in this isolated test. The legacy
        # source digest omitted tick_size; the new native commitment must bind it.
        f["D1"]["tick_size"]=.01
        a["special_data"]={"tick_size_verified":True}
        with tempfile.TemporaryDirectory() as d, ZoneRegistry(Path(d)/"source.sqlite") as source, ZoneRegistry(Path(d)/"native.sqlite") as native:
            def build(at):
                s=build_verified_snapshot(f,a,"TEST-SNAPSHOT",at,"D1",registry=source,
                      verified_at=VERIFIED,**reviews(inspect_formal_prefix(f,a,at)))
                self.assertTrue(s.proof_bound(),s.reasons)
                return catalog_from_verified_snapshot(s,rules_hash="rules"),SnapshotClockEvidence(s,source,s.registry_known_at)
            def capture(cat,clock):
                return capture_current_native_catalog(native,cat,clock,f,a,snapshot_id="TEST-SNAPSHOT",timeframe="D1",rules_hash="rules")
            def read(cat,clock,deadline):
                return read_native_catalog_observation(native,cat,clock,f,a,snapshot_id="TEST-SNAPSHOT",
                    timeframe="D1",market_as_of=cat.as_of,latest_decision_at=deadline,rules_hash="rules")
            oldcat,oldclock=build(CUT-pd.Timedelta(days=1))
            first=capture(oldcat,oldclock)
            self.assertTrue(first["native_observation_verified"],first)
            self.assertFalse(first["formal_eligible"])
            self.assertFalse(first["idempotent_existing_observation"])
            now=pd.Timestamp.now(tz="UTC")
            self.assertEqual(read(oldcat,oldclock,now)["native_observation_sha256"],first["native_observation_sha256"])
            self.assertEqual(first["technical_tick_component"]["status"],"EXPLICIT_APPROVED_PREFIX_TICK_CAPTURED")
            self.assertEqual(first["technical_tick_component"]["tick_size"],.01)
            changed={**f,"D1":f["D1"].assign(tick_size=.02)}
            altered=read_native_catalog_observation(native,oldcat,oldclock,changed,a,snapshot_id="TEST-SNAPSHOT",
                timeframe="D1",market_as_of=oldcat.as_of,latest_decision_at=now,rules_hash="rules")
            self.assertFalse(altered["native_observation_verified"])
            self.assertEqual(altered["reason"],"NATIVE_REGISTRY_EXACT_CATALOG_OR_PREFIX_MISMATCH")
            self.assertFalse(read(oldcat,oldclock,oldclock.snapshot.registry_known_at)["native_observation_verified"])
            duplicate=capture(oldcat,oldclock)
            self.assertEqual(duplicate["native_batch_id"],first["native_batch_id"])
            self.assertTrue(duplicate["idempotent_existing_observation"])
            cat,clock=build(CUT)
            second=capture(cat,clock)
            self.assertTrue(second["native_observation_verified"],second)
            self.assertFalse(second["formal_eligible"])
            self.assertNotEqual(first["native_batch_id"],second["native_batch_id"])
            self.assertEqual(first["stable_scope"],second["stable_scope"])
            oldrows=first["eligible_candidate_versions"];rows=second["eligible_candidate_versions"]
            common=set(oldrows)&set(rows)
            self.assertTrue(common)
            self.assertTrue(any(oldrows[k]["native_zone_id"]==rows[k]["native_zone_id"] for k in common))
            for k in common:
                self.assertEqual(oldrows[k]["native_zone_id"],rows[k]["native_zone_id"])
                self.assertLessEqual(oldrows[k]["native_zone_version"],rows[k]["native_zone_version"])
            # Later actual observation cannot replace an earlier read.
            old_read=read(oldcat,oldclock,first["native_recorded_at"])
            self.assertEqual(old_read["native_batch_id"],first["native_batch_id"])
            self.assertFalse(read(oldcat,oldclock,pd.Timestamp.now(tz="UTC"))["native_observation_verified"])
            self.assertEqual(capture(oldcat,oldclock)["reason"],"NATIVE_MARKET_ROOT_REGRESSION")
            # Different authenticated source proof of same market root is
            # not allowed to rewrite the first actual observation.
            revisedcat,revisedclock=build(CUT)
            self.assertEqual(capture(revisedcat,revisedclock)["reason"],"NATIVE_MARKET_ROOT_CONFLICT_NO_REWRITE")
            self.assertFalse(capture(replace(cat,zones=()),clock)["native_observation_verified"])
            # Raw caller generic append cannot nominate a backdated native clock.
            stable=native_catalog_scope(a["instrument_id"],"D1","rules")
            with self.assertRaisesRegex(ValueError,"NATIVE_CATALOG_REQUIRES_ACTUAL_CLOCK_APPEND"):
                native.append(stable,{},CUT)
            # Direct actual-clock native append still cannot evade the
            # transaction's increasing-market-root check.
            old_auth=authenticate_cutoff_catalog(oldcat,oldclock,f,a,snapshot_id="TEST-SNAPSHOT",
                timeframe="D1",market_as_of=oldcat.as_of,latest_decision_at=pd.Timestamp.now(tz="UTC"),rules_hash="rules")
            groups,_,_,links=_cluster_material(oldclock.snapshot,pd.Timestamp.now(tz="UTC"))
            with self.assertRaisesRegex(ValueError,"NATIVE_CATALOG_NONINCREASING"):
                native.append_native_catalog(stable,groups,parent_links=links,
                    commitment_builder=lambda at:_commitment(f,oldcat,oldclock.snapshot,at,old_auth,a))
            self.assertEqual(native.as_of(stable,pd.Timestamp.now(tz="UTC"))["batch_id"],second["native_batch_id"])
            # Partial map accepts only current root. Earlier late-created
            # source/capture observations have no earlier possession.
            report=authenticate_native_historical_catalogs(native,f,a,snapshot_id="TEST-SNAPSHOT",
                cutoff=pd.Timestamp.now(tz="UTC"),rules_hash="rules",
                catalogs={("D1",oldcat.as_of.isoformat()):oldcat,("D1",cat.as_of.isoformat()):cat},
                catalog_clocks={("D1",oldcat.as_of.isoformat()):oldclock,("D1",cat.as_of.isoformat()):clock})
            self.assertEqual(report["required_catalog_count"],32)
            self.assertEqual(report["original_catalog_authentication"]["verified_catalog_count"],1)
            self.assertEqual(report["verified_native_count"],1)
            self.assertFalse(report["native_catalog_map_verified"])
            self.assertFalse(report["formal_eligible"])
            self.assertEqual(report["root_readiness_counts"],{
                "ORIGINAL_CATALOG_OR_CLOCK_MISSING":30,
                "ORIGINAL_CATALOG_AUTHENTICATED_CURRENTLY_NOT_BY_DEADLINE":1,
                "VERIFIED_BY_ORIGINAL_DEADLINE":1})
            self.assertEqual(report["root_timing_budget_counts"]["next_start_zero"],31)
            oldrow=next(x for x in report["root_readiness"] if x["market_as_of"]==oldcat.as_of.isoformat())
            self.assertFalse(oldrow["native_by_deadline_verified"])
            self.assertTrue(oldrow["currently_authenticated_original_only"])
            self.assertTrue(oldrow["currently_verified_late_native"])
            self.assertEqual(oldrow["current_native_recorded_at"],first["native_recorded_at"])
            exact=native.native_catalog_batch_for_market_root(stable,oldcat.as_of,pd.Timestamp.now(tz="UTC"))
            self.assertEqual(exact["batch_id"],first["native_batch_id"])
            self.assertIsNone(native.native_catalog_batch_for_market_root(stable,oldcat.as_of,oldcat.as_of))
            with self.assertRaisesRegex(ValueError,"NATIVE_CATALOG_SCOPE_REQUIRED"):
                native.native_catalog_batch_for_market_root("other",oldcat.as_of,pd.Timestamp.now(tz="UTC"))

    def test_latest_capture_exact_calendar_preflight_no_historic_root_list(self):
        f,a=fixture();f["D1"]["tick_size"]=.01;a["special_data"]={"tick_size_verified":True}
        with tempfile.TemporaryDirectory() as d,ZoneRegistry(Path(d)/"source.sqlite") as source,ZoneRegistry(Path(d)/"native.sqlite") as native:
            snapshot=build_verified_snapshot(f,a,"TEST-SNAPSHOT",CUT,"D1",registry=source,
                verified_at=VERIFIED,**reviews(inspect_formal_prefix(f,a,CUT)))
            self.assertTrue(snapshot.proof_bound(),snapshot.reasons)
            cat=catalog_from_verified_snapshot(snapshot,rules_hash="rules")
            clock=SnapshotClockEvidence(snapshot,source,snapshot.registry_known_at)
            now=pd.Timestamp.now(tz="UTC");key=("D1",CUT.isoformat())
            calendar=VerifiedCalendar(a["instrument_id"],"D1",now,tuple(f["D1"].index),"SYNTHETIC-calendar","SYNTHETIC-source",True,True,True)
            def capture(cats={key:cat},clocks={key:clock},cal={"D1":calendar}):
                return capture_latest_native_catalogs(native,f,a,snapshot_id="TEST-SNAPSHOT",review_as_of=now,
                    rules_hash="rules",calendars=cal,catalogs=cats,catalog_clocks=clocks)
            bad=capture(cats={**{key:cat},("D1",(CUT-pd.Timedelta(days=1)).isoformat()):cat})
            self.assertIn("LATEST_NATIVE_CAPTURE_EXACT_ROOT_SCOPE_REQUIRED",bad["reasons"])
            self.assertTrue(any("CALENDAR" in x for x in capture(cal={})["reasons"]))
            self.assertEqual(native.db.execute("SELECT COUNT(*) FROM batches").fetchone()[0],0)
            first=capture();self.assertEqual(first["status"],"CURRENT_NATIVE_LATEST_ROOTS_RECORDED",first)
            self.assertFalse(first["formal_eligible"]);self.assertEqual(first["captured_period_count"],1)
            self.assertGreaterEqual(pd.Timestamp(first["captured_observations"][0]["native_recorded_at"]),now)
            self.assertNotIn("eligible_candidate_versions",first["captured_observations"][0])
            second=capture();self.assertTrue(second["captured_observations"][0]["idempotent_existing_observation"])
            self.assertEqual(first["captured_observations"][0]["native_batch_id"],second["captured_observations"][0]["native_batch_id"])
            self.assertEqual(native.db.execute("SELECT COUNT(*) FROM batches").fetchone()[0],1)

    def test_positive_clock_budget_does_not_prove_possession(self):
        f,a=fixture();f["D1"].loc[CUT,"bar_start"]=CUT-pd.Timedelta(hours=21)
        report=authenticate_historical_catalogs(f,a,snapshot_id="TEST-SNAPSHOT",cutoff=CUT,rules_hash="rules",catalogs={},catalog_clocks={})
        self.assertEqual(report["required_catalog_count"],32)
        slot=report["root_readiness"][-2]
        self.assertEqual(slot["time_budget_seconds"],10800)
        self.assertEqual(slot["deadline_kind"],"NEXT_BAR_START")
        self.assertFalse(slot["original_catalog_by_deadline_verified"])
        self.assertFalse(report["catalog_map_verified"])

    def test_stable_scope_isolated(self):
        a=native_catalog_scope("X","D1","R");self.assertNotEqual(a,native_catalog_scope("X","H4","R"))
        self.assertNotEqual(a,native_catalog_scope("X","D1","R2"))
        self.assertNotEqual(a,native_catalog_scope("XX","D1","R"))
        with self.assertRaises(ValueError):native_catalog_scope("X","W1","R")
