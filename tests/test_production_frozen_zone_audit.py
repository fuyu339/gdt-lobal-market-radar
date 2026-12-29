import unittest,tempfile
from pathlib import Path
from src.production.structure.frozen_audit import audit_frozen_zone_parent
from src.production.structure.fusion_audit import _hash
from src.production.structure.automatic import calculate_automatic_structure
from src.production.structure.registry import ZoneRegistry

class FrozenZoneAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_production_structure_event_identity import nested_synthetic_frames
        f,fin,cut=nested_synthetic_frames()
        cls.frames={t:x.assign(instrument_id='SYNTH') for t,x in f.items()}
        cls.fin=fin.assign(instrument_id='SYNTH');cls.cut=cut
    def test_actual_version_and_parent_registry_never_promotes_subset(self):
        # Fictional simulation clock only; no real historical backdating.
        with tempfile.TemporaryDirectory() as d,ZoneRegistry(Path(d)/"synthetic.sqlite") as registry:
            scope="SYNTHETIC_ONLY:test-frozen-zone"
            det=calculate_automatic_structure(self.frames,self.cut,event_frame=self.fin,include_raw_evidence=True,
                registry=registry,registry_scope=scope,known_at=self.cut)
            price=float(self.frames["D1"].close.iloc[-1])
            z=min((z for z in det["zones"]["D1"] if z.kind=="support" and z.associated_mn_w1),
                  key=lambda z:max(0,z.zone_lower-price,price-z.zone_upper))
            r=audit_frozen_zone_parent(self.frames,self.fin,self.cut,z.zone_id,instrument_id="SYNTH",detected=det,
                registry=registry,registry_scope=scope,expected_registry_version=1)
            self.assertEqual(r["proof_sha256"],_hash({k:v for k,v in r.items() if k!="proof_sha256"}))
            self.assertTrue(r["exact_actual_candidate_match"])
            self.assertTrue(r["exact_frozen_version_match"])
            # The unresolved impulse role is excluded by the approved completion gate.
            # Exact horizontal subset geometry does not grant complete seven-method qualification.
            self.assertTrue(r["exact_subset_zone_match"])
            self.assertIn("full_fusion_proof_sha256",r)
            self.assertFalse(r["complete_method_qualifications_verified"])
            self.assertFalse(r["complete_fusion_impact_closure_verified"])
            self.assertNotIn("EXACT_SUBSET_CHILD_MEMBERSHIP_OR_GEOMETRY_MISSING",r["reasons"])
            self.assertNotIn("EXACT_SUBSET_PARENT_MEMBERSHIP_OR_GEOMETRY_MISSING",r["reasons"])
            chosen=next(row for row in r["candidate_match_inventory"] if row["zone_id"]==z.zone_id)
            self.assertTrue(chosen["exact_child"])
            self.assertEqual(r["exact_subset_parent_match"],chosen["exact_link"])
            self.assertTrue(any(not row["exact_child"] for row in r["candidate_match_inventory"]))
            self.assertTrue(all(not row["all_subset_checks"] or all(row[k] for k in ("exact_child","exact_parent","exact_link","exact_ratings","exact_ledgers")) for row in r["candidate_match_inventory"]))
            self.assertFalse(r["all_candidate_match_checks"])
            self.assertFalse(r["formal_eligible"])
            self.assertFalse(r["obstacle_set_verified"])
    def test_tampered_raw_evidence_even_with_unchanged_snapshot_digest_rejected(self):
        from dataclasses import replace
        det=calculate_automatic_structure(self.frames,self.cut,event_frame=self.fin,include_raw_evidence=True)
        payload={**det,"raw_method_evidence":{t:dict(v) for t,v in det["raw_method_evidence"].items()}}
        records=payload["raw_method_evidence"]["D1"]["horizontal"]
        z=records[0]
        payload["raw_method_evidence"]["D1"]["horizontal"]=(replace(z,zone_lower=z.zone_lower+.01),)+records[1:]
        selected=det["zones"]["D1"][0]
        r=audit_frozen_zone_parent(self.frames,self.fin,self.cut,selected.zone_id,instrument_id="SYNTH",
             detected=payload,include_subset_diagnostic=False)
        self.assertIn("SUPPLIED_DETECTOR_SNAPSHOT_MISMATCH",r["reasons"])
        self.assertFalse(r["all_candidate_match_checks"])
    def test_signal_chronology_rejects_nonlater_and_unobserved_close(self):
        import pandas as pd
        for t in (self.cut,self.cut+pd.Timedelta(seconds=1)):
            with self.assertRaisesRegex(ValueError,"signal bar close"):
                audit_frozen_zone_parent(self.frames,self.fin,self.cut,"UNKNOWN",instrument_id="SYNTH",signal_start=t)
if __name__=="__main__":unittest.main()
