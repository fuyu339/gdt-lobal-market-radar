"""Pure graph contract tests, not a fabricated full market proof.

Actual evidence authority remains audit_full_fused_candidate_roles which
recomputes every raw receipt. These tests exercise only influence closure
on explicit hypothetical already-reviewed decision records.
"""
import unittest
from src.production.structure.full_fusion_audit import audit_full_fusion_impact_scope
from src.production.structure.fusion_audit import _hash

class CompleteFusionScopeTests(unittest.TestCase):
    def test_full_candidate_gate_does_not_require_horizontal_subset(self):
        from src.production.structure.frozen_audit import FULL_FROZEN_MATCH_FIELDS,complete_frozen_candidate_gate
        hypothetical={k:True for k in FULL_FROZEN_MATCH_FIELDS}
        hypothetical.update(exact_subset_zone_match=False,exact_subset_parent_match=False)
        self.assertTrue(complete_frozen_candidate_gate(hypothetical))
        for key in FULL_FROZEN_MATCH_FIELDS:
            self.assertFalse(complete_frozen_candidate_gate({**hypothetical,key:None}))
        self.assertFalse(complete_frozen_candidate_gate({**hypothetical,"complete_fusion_impact_closure_verified":1}))
    def fixture(self):
        receipts={};rows={};atrs={t:1. for t in ("MN","W1","D1","H4")}
        def raw(t,z,m,lo,hi,disp="VERIFIED_AUXILIARY",role="support"):
            key=(t,z);receipts[key]={"timeframe":t,"zone_id":z,"method":m,"geometry":(lo,hi),"disposition":disp,"current_role":role};return key
        a=raw("D1","a","horizontal",10.,10.15,"VERIFIED_HORIZONTAL");b=raw("D1","b","impulse_origin",10.1,10.3)
        c=raw("W1","c","trendline",10.05,10.05);d=raw("W1","d","channel",10.12,10.12)
        raw("MN","remote","impulse_origin",40.,40.2,"UNKNOWN","unknown")
        def row(id,t,keys,parent=None):
            rows[id]={"timeframe":t,"kind":"support","constituents":tuple(k[1] for k in keys),"actual_parent_id":parent,
              "member_proofs":tuple({"zone_id":k[1],"method":receipts[k]["method"],"status":"VERIFIED","role":"support","raw_receipt_sha256":_hash(receipts[k])} for k in keys),
              "all_actual_members_verified":True,"local_ledger_verified":True,"local_rating_exact":True,"parent_rating_exact":True}
        row("child","D1",[a,b],"parent");row("parent","W1",[c,d])
        return receipts,rows,atrs,raw
    def test_nonhorizontal_retained_and_disconnected_unknown_not_gate(self):
        r,z,a,_=self.fixture();out=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
        self.assertTrue(out["complete_method_qualifications_verified"]);self.assertTrue(out["complete_fusion_impact_closure_verified"])
        self.assertEqual(len(out["relevant_raw_keys"]),4)
        self.assertEqual(len(out["unresolved_outside_scope"]),1)
        self.assertIn(("D1","b"),out["relevant_raw_keys"]);self.assertIn(("W1","d"),out["relevant_raw_keys"])
    def test_near_unknown_and_ratings_competitor_and_omitted_verified_fail(self):
        for t,m,lo,hi,disp,role in (("D1","impulse_origin",10.5,10.6,"UNKNOWN","unknown"),
                ("MN","trendline",10.8,10.8,"UNKNOWN","unknown"),
                ("W1","channel",10.5,10.5,"VERIFIED_AUXILIARY","support")):
            r,z,a,raw=self.fixture();key=raw(t,"extra",m,lo,hi,disp,role)
            out=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
            self.assertFalse(out["complete_method_qualifications_verified"]);self.assertFalse(out["complete_fusion_impact_closure_verified"])
            self.assertIn(key,out["relevant_raw_keys"])
    def test_exact_cutoff_exclusion_and_overwidth_unknown_and_tampered_receipt(self):
        r,z,a,raw=self.fixture();raw("D1","wide","impulse_origin",9.5,11.5,"UNKNOWN","unknown")
        raw("W1","inactive","horizontal",10.,10.1,"EXCLUDED_THIS_CUTOFF","support")
        out=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
        self.assertFalse(out["complete_fusion_impact_closure_verified"]);self.assertEqual(out["exact_raw_exclusion_count"],1)
        self.assertIn(("D1","wide"),out["overwidth_relevant_keys"])
        self.assertIn((("D1","wide"),"OVERWIDTH_RAW_CANDIDATE_INFLUENCE_UNRESOLVED"),out["unresolved_relevant"])
        r[("D1","a")]["geometry"]=(10.01,10.15)
        with self.assertRaisesRegex(ValueError,"HASH_MISMATCH"):
            audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
    def test_overwidth_distant_unknown_and_bridge_are_not_width_exclusions(self):
        r,z,a,raw=self.fixture();raw("D1","farwide","impulse_origin",50.,53.,"UNKNOWN","unknown")
        out=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
        self.assertTrue(out["complete_fusion_impact_closure_verified"])
        self.assertIn(("D1","farwide"),out["overwidth_outside_scope"])
        self.assertEqual(out["exact_raw_exclusion_count"],0)
        raw("D1","bridgewide","impulse_origin",10.9,48.9,"UNKNOWN","unknown")
        out=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
        self.assertFalse(out["complete_fusion_impact_closure_verified"])
        self.assertIn(("D1","bridgewide"),out["overwidth_relevant_keys"])
        self.assertIn(("D1","farwide"),out["overwidth_outside_scope"])
        # Move far envelope close enough for a possible chain; don't infer
        # isolated width-only exclusion.
        r[("D1","farwide")]["geometry"]=(49.5,53.)
        out=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
        self.assertIn(("D1","farwide"),out["overwidth_relevant_keys"])
    def test_global_method_coverage_and_incomplete_relevant_actual_fusion_fail(self):
        r,z,a,_=self.fixture()
        self.assertFalse(audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=27)["complete_fusion_impact_closure_verified"])
        z["parent"]["local_ledger_verified"]=False
        out=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
        self.assertTrue(out["complete_method_qualifications_verified"]);self.assertFalse(out["complete_fusion_impact_closure_verified"])
if __name__=="__main__":unittest.main()
