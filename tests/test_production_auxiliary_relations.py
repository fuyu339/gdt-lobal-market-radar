import unittest
from types import SimpleNamespace
import pandas as pd
from src.production.structure.auxiliary_relation_audit import audit_auxiliary_relations
from src.production.structure.fusion_audit import _hash

class AuxiliaryRelationsTests(unittest.TestCase):
    def make(self):
        idx=pd.date_range("2024-01-01",periods=22,freq="D",tz="UTC");cut=idx[-1]
        f=pd.DataFrame({"close":[100.4]*22},index=idx)
        fib=SimpleNamespace(confirmed_at=idx[-1],anchor_dates=(idx[18],idx[19]),zone_lower=100.,zone_upper=100.)
        den=SimpleNamespace(confirmed_at=cut,anchor_dates=tuple(idx[10:17]),zone_lower=100.,zone_upper=101.)
        def raw_r(z,m,**kw):
            return dict(method=m,raw_confirmed_at=str(z.confirmed_at),geometry=(z.zone_lower,z.zone_upper),**kw)
        receipts={("MN","fib"):raw_r(fib,"fibonacci",disposition="UNKNOWN",current_role="unknown"),
                  ("MN","den"):raw_r(den,"density",disposition="VERIFIED_AUXILIARY",current_role="both",basis="AUDITED_HISTORICAL_DENSITY_BOTH_ROLES")}
        confirmed=dict(timeframe="MN",kind="resistance",bounds=(100.2,100.8),constituents=("h",),
           all_actual_members_verified=True,local_ledger_verified=True,local_rating_exact=True,full_test_count=1,
           full_event_ledger=(("event",str(idx[16]),1.0),),member_proofs=({"method":"horizontal","status":"VERIFIED"},))
        unresolved=dict(confirmed,bounds=(100.,101.),constituents=("fib","den"),all_actual_members_verified=False,local_ledger_verified=False)
        return dict(frames={"MN":f},raw={("MN","fib"):fib,("MN","den"):den},receipts=receipts,
                    rows={"confirmed":confirmed,"unresolved":unresolved},
                    points={"MN":((18,"support",99.,19),(19,"resistance",101.,20))},atrs={"MN":1.},
                    cutoff=cut,review_sha256="review",prefix_sha256="prefix",instrument_id="TOY")
    def test_separate_relation_does_not_promote_unresolved_cluster(self):
        result=audit_auxiliary_relations(**self.make());r=result["fib_supplement_relations"][0]
        self.assertEqual(r["ratio"],.5)
        self.assertEqual(len(r["nearby_observed_regions"]),2)
        self.assertEqual(tuple(w["zone_id"] for w in r["confirmed_region_witnesses"]),("confirmed",))
        self.assertTrue(r["confirmed_region_witnesses"][0]["would_extend_existing_geometry"])
        self.assertFalse(r["directional_member_verified"])
        self.assertFalse(r["full_influence_closed"])
        self.assertFalse(r["standalone_high_grade_eligible"])
        d=result["neutral_density_barriers"][0]
        self.assertIsNone(d["directional_role"]);self.assertEqual(d["observed_close_count"],7)
        self.assertFalse(d["creates_independent_tests"])
        self.assertEqual(result["proof_sha256"],_hash({k:v for k,v in result.items() if k!="proof_sha256"}))
    def test_no_circular_or_unverified_nearby_witness(self):
        x=self.make();x["rows"]["confirmed"]["constituents"]=("h","fib")
        self.assertFalse(audit_auxiliary_relations(**x)["fib_supplement_relations"])
        x=self.make();x["rows"]["confirmed"]["bounds"]=(100.26,100.8)
        self.assertFalse(audit_auxiliary_relations(**x)["fib_supplement_relations"])
        x=self.make();x["receipts"][("MN","den")]["basis"]="UNKNOWN"
        self.assertFalse(audit_auxiliary_relations(**x)["neutral_density_barriers"])
        x=self.make();x["raw"][("MN","fib")].confirmed_at=x["cutoff"]+pd.Timedelta(days=1)
        with self.assertRaises(ValueError):audit_auxiliary_relations(**x)

if __name__=="__main__":unittest.main()
