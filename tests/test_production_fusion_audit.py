"""Independent candidate-fusion audit; no formal evidence promotion."""
import unittest
from dataclasses import replace
import pandas as pd
from src.production.structure import cluster_price_candidates,ProductionZone
from src.production.structure.fusion_audit import audit_clusters,recompute_candidate_fusion_audit,independently_fuse_verified_horizontal_subset
from src.production.integration.synthetic_pipeline import nested_synthetic_frames
from src.production.structure.automatic import calculate_automatic_structure

class CandidateFusionAudit(unittest.TestCase):
    def test_independent_partition_rejects_omission_duplicate_future(self):
        t=pd.Timestamp("2025-01-01T00:00Z")
        def zone(id,lo,hi):
            return ProductionZone(id,"D1","support",lo,hi,(t,),t,t,0,0,0,None)
        z=[zone("a",1,1.2),zone("b",1.4,1.6),zone("c",1.8,2.4),zone("wide",3,5)]
        claimed=cluster_price_candidates(z,1.)
        self.assertEqual(audit_clusters(z,1.,t,claimed).state,"MATCH")
        bad={**claimed,"clusters":claimed["clusters"][:-1]}
        self.assertEqual(audit_clusters(z,1.,t,bad).state,"MISMATCH")
        with self.assertRaises(ValueError):audit_clusters(z+[z[0]],1.,t,claimed)
        with self.assertRaises(ValueError):audit_clusters(z+[replace(z[0],zone_id="future",created_at=t+pd.Timedelta(days=1))],1.,t,claimed)
    def test_real_nested_synthetic_candidate_fusion_and_parent_tamper(self):
        f,raw,c=nested_synthetic_frames();f={tf:x.assign(instrument_id="SYNTHETIC_FUSION") for tf,x in f.items()}
        raw=raw.assign(instrument_id="SYNTHETIC_FUSION")
        det=calculate_automatic_structure(f,c,event_frame=raw,include_raw_evidence=True)
        proof=recompute_candidate_fusion_audit(f,raw,c,det)
        self.assertEqual(proof["status"],"MATCH",proof["reasons"])
        self.assertEqual(proof["expected_sha256"],proof["actual_sha256"])
        self.assertFalse(proof["formal_eligible"]);self.assertFalse(proof["obstacle_set_verified"])
        self.assertEqual(proof["scope_status"],"SAME_INSTRUMENT_PREFIX_BOUND")
        sub=independently_fuse_verified_horizontal_subset(f,raw,c,det,instrument_id="SYNTHETIC_FUSION")
        self.assertGreater(sub["verified_unconverted_count"],0)
        self.assertGreater(sub["fused_event_max"],5)
        self.assertGreater(sub["parent_links"],0)
        self.assertFalse(sub["formal_eligible"]);self.assertFalse(sub["obstacle_set_verified"])
        changed={**det,"zones":dict(det["zones"])}
        tf="D1";z=list(changed["zones"][tf]);i=next(i for i,a in enumerate(z) if a.parent_zone_id)
        z[i]=replace(z[i],parent_zone_id="FORGED",zone_stars=5.)
        changed["zones"][tf]=tuple(z)
        bad=recompute_candidate_fusion_audit(f,raw,c,changed)
        self.assertEqual(bad["status"],"MISMATCH")
        self.assertNotEqual(bad["expected_sha256"],bad["actual_sha256"])
if __name__=="__main__":unittest.main()
