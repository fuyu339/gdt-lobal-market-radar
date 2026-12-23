"""Production v4.2 §12.9 append-only persistent candidate zone registry."""
from dataclasses import replace
from pathlib import Path
import sqlite3
import os,stat
import tempfile
import unittest
import pandas as pd
from src.production.structure import ProductionZone,Reaction,cluster_price_candidates,record_cluster_versions
from src.production.structure.registry import ZoneRegistry


def ts(day):return pd.Timestamp("2026-01-01T00:00Z")+pd.Timedelta(days=day)
def zone(zid,tf="D1",low=9.,high=10.,anchors=(0,3,5,10)):
    rx=tuple(Reaction(ts(i),ts(i+2),ts(i+3),i,i+2,i+3,.75,"CONFIRMED") for i in anchors)
    return ProductionZone(zid,tf,"support",low,high,tuple(r.anchor_at for r in rx),ts(13),ts(13),13,13,len(rx),.75,
                          reactions=rx,last_test_at=rx[-1].anchor_at)
def clustering(*zones):return cluster_price_candidates(zones,2.)
def get_by_tf(snapshot,tf):return next(x for x in snapshot["zones"] if x["timeframe"]==tf)

class ZoneRegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"zones.sqlite3"
    def tearDown(self):
        self.tmp.cleanup()
    def test_reopen_changed_geometry_and_parent_version_frozen(self):
        parent=zone("p","W1",9,10);child=zone("c","D1",9,9.6)
        cl=clustering(parent,child)
        d=record_cluster_versions(cl,ts(15))
        ids={c.timeframe:c.zone_id for c in d.values()}
        links={ids["D1"]:ids["W1"]}
        with ZoneRegistry(self.path) as reg:
            first=reg.append("EURUSD",cl,ts(15),parent_links=links)
            self.assertFalse(first["formal_eligible"])
            self.assertEqual(get_by_tf(first,"D1")["parent_zone_version"],1)
        with ZoneRegistry(self.path) as reg:
            changed=reg.append("EURUSD",clustering(replace(parent,zone_upper=10.2),child),ts(16),parent_links=links)
            self.assertEqual(get_by_tf(changed,"W1")["zone_version"],2)
            self.assertEqual(get_by_tf(changed,"D1")["parent_zone_version"],2)
            self.assertEqual(get_by_tf(changed,"D1")["zone_version"],2)
            self.assertEqual(reg.as_of("EURUSD",ts(15)),first)
            self.assertIsNone(reg.get_version("EURUSD",ids["W1"],2,ts(15)))
            self.assertEqual(reg.get_version("EURUSD",ids["W1"],1,ts(16))["zone_upper"],10)
            self.assertEqual(reg.get_version("EURUSD",ids["W1"],2,ts(16))["zone_upper"],10.2)
            self.assertEqual(get_by_tf(first,"W1")["first_known_at"],get_by_tf(changed,"W1")["first_known_at"])
    def test_duplicate_idempotent_deterministic_order_and_unmodified_next_day(self):
        a=zone("a",high=9.6);b=zone("b",low=9.3,high=9.8)
        with ZoneRegistry(self.path) as reg:
            first=reg.append("EURUSD",clustering(a,b),ts(15))
            self.assertEqual(reg.append("EURUSD",clustering(b,a),ts(15)),first)
            second=reg.append("EURUSD",clustering(b,a),ts(16))
            self.assertEqual(second["zones"],first["zones"])
            self.assertEqual(reg.db.execute("SELECT count(*) FROM zone_versions").fetchone()[0],1)
    def test_gap_of_five_deduplicate_methods(self):
        a=zone("a",anchors=(0,3,5,10));b=replace(a,zone_id="b",evidence_types=("density",))
        with ZoneRegistry(self.path) as reg:
            snap=reg.append("EURUSD",clustering(a,b),ts(15))
            z=snap["zones"][0]
            self.assertEqual(z["independent_test_lower_bound"],3)
            self.assertEqual([x["anchor_idx"] for x in z["independent_tests"]],[0,5,10])
            self.assertEqual(len(set(x["evidence_id"] for x in z["independent_tests"])),3)
            self.assertEqual(set(z["constituent_ids"]),{"a","b"})
            self.assertEqual(set(z["method_candidates"]),{"density","horizontal"})
            self.assertFalse(z["formal_eligible"])
    def test_empty_missing_and_reappearance_do_not_reset(self):
        a=zone("a")
        with ZoneRegistry(self.path) as reg:
            self.assertIsNone(reg.as_of("EURUSD",ts(14)))
            snap=reg.append("EURUSD",clustering(a),ts(15))
            zid=snap["zones"][0]["zone_id"]
            reg.append("EURUSD",clustering(),ts(16))
        with ZoneRegistry(self.path) as reg:
            self.assertEqual(reg.as_of("EURUSD",ts(16))["zones"],[])
            self.assertIsNone(reg.as_of("OTHER",ts(16)))
            new=reg.append("EURUSD",clustering(replace(a,zone_upper=10.2)),ts(17))["zones"][0]
            self.assertEqual(new["zone_version"],2)
            self.assertEqual(new["first_known_at"],snap["zones"][0]["first_known_at"])
            self.assertEqual(reg.get_version("EURUSD",zid,1,ts(17))["zone_upper"],10)
    def test_backdating_conflicts_and_atomic_reject(self):
        a=zone("a")
        with ZoneRegistry(self.path) as reg:
            original=reg.append("EURUSD",clustering(a),ts(15))
            with self.assertRaisesRegex(ValueError,"conflicting revision"):
                reg.append("EURUSD",clustering(replace(a,zone_upper=10.1)),ts(15))
            with self.assertRaisesRegex(ValueError,"backdate"):
                reg.append("EURUSD",clustering(a),ts(14))
            self.assertEqual(reg.as_of("EURUSD",ts(16)),original)
            with self.assertRaises(ValueError):
                reg.append("EURUSD",clustering(a),ts(16),parent_links={"bad":"missing"})
            self.assertEqual(reg.db.execute("SELECT count(*) FROM batches").fetchone()[0],1)
    def test_future_and_inconsistent_evidence_rejected(self):
        a=zone("a")
        with ZoneRegistry(self.path) as reg:
            future=replace(a,reactions=(replace(a.reactions[0],last_observed_at=ts(16)),))
            with self.assertRaisesRegex(ValueError,"future"):
                reg.append("EURUSD",clustering(future),ts(15))
            bad=replace(a,zone_id="b",reactions=(replace(a.reactions[0],anchor_at=ts(1)),))
            with self.assertRaisesRegex(ValueError,"anchor index/date conflict"):
                reg.append("EURUSD",clustering(a,bad),ts(15))
            self.assertIsNone(reg.as_of("EURUSD",ts(15)))
    def test_private_permissions_and_tamper_detection(self):
        old_umask=os.umask(0)
        try:
            with ZoneRegistry(self.path) as reg:
                snap=reg.append("EURUSD",clustering(zone("a")),ts(15))
                self.assertEqual(stat.S_IMODE(self.path.stat().st_mode),0o600)
                zid=snap["zones"][0]["zone_id"]
                self.assertEqual(reg.get_version("EURUSD",zid,1,ts(15)),snap["zones"][0])
                # Explicitly simulate out-of-band corruption (not an app
                # capability or security circumvention); hash must fail closed.
                reg.db.execute("DROP TRIGGER zone_versions_no_update")
                reg.db.execute("UPDATE zone_versions SET payload_json=replace(payload_json,'CANDIDATE_ONLY','CORRUPT')")
                reg.db.commit()
                with self.assertRaisesRegex(ValueError,"INTEGRITY"):
                    reg.get_version("EURUSD",zid,1,ts(15))
                with self.assertRaisesRegex(ValueError,"INTEGRITY"):
                    reg.as_of("EURUSD",ts(15))
            p=Path(self.tmp.name)/"linked.sqlite"
            p.symlink_to(self.path)
            with self.assertRaises(ValueError):ZoneRegistry(p)
        finally:os.umask(old_umask)
    def test_batch_missing_member_cannot_be_mistaken_for_audited_empty(self):
        with ZoneRegistry(self.path) as reg:
            reg.append("EURUSD",clustering(zone("a")),ts(15))
            reg.db.execute("DROP TRIGGER batch_zones_no_delete")
            reg.db.execute("DELETE FROM batch_zones")
            reg.db.commit()
            with self.assertRaisesRegex(ValueError,"MEMBERSHIP_INTEGRITY"):
                reg.as_of("EURUSD",ts(15))
    def test_append_only_triggers_and_scope(self):
        a=zone("a")
        with ZoneRegistry(self.path) as reg:
            reg.append("EURUSD",clustering(a),ts(15))
            for stmt in ("UPDATE zone_versions SET payload_json='corrupt'","DELETE FROM batches","UPDATE batch_zones SET zone_version=3"):
                with self.assertRaisesRegex(sqlite3.IntegrityError,"APPEND_ONLY"):
                    reg.db.execute(stmt)
                reg.db.rollback()
            self.assertIsNone(reg.as_of("GBPUSD",ts(15)))
            self.assertEqual(reg.append("GBPUSD",clustering(a),ts(14))["zones"][0]["zone_version"],1)

if __name__=="__main__":unittest.main()
