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
        a=raw("D1","a","horizontal",10.,10.15,"VERIFIED_HORIZONTAL");b=raw("D1","b","trendline",10.1,10.3)
        c=raw("W1","c","trendline",10.05,10.05);d=raw("W1","d","channel",10.12,10.12)
        raw("MN","remote","impulse_origin",40.,40.2,"UNKNOWN","unknown")
        def row(id,t,keys,parent=None):
            rows[id]={"timeframe":t,"kind":"support","bounds":(min(receipts[k]["geometry"][0] for k in keys),max(receipts[k]["geometry"][1] for k in keys)),"constituents":tuple(k[1] for k in keys),"actual_parent_id":parent,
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
    def test_stale_verified_impulse_member_cannot_close_formal_scope(self):
        from src.production.structure.full_fusion_audit import build_full_influence_graph
        r,z,a,_=self.fixture();key=("D1","b")
        r[key]["method"]="impulse_origin"
        # Even a newer approved conditional research role cannot turn a
        # historical display member into a formal verified role. Maintain
        # both influence hypotheses and fail closure on the same candidate.
        r[key]["research_auxiliary_role"]={"status":"CONDITIONAL_RESEARCH_AUXILIARY_ROLE_ONLY","research_auxiliary_direction":"support","formal_role_eligible":False}
        for m in z["child"]["member_proofs"]:
            if m["zone_id"]==key[1]:
                m["method"]="impulse_origin";m["raw_receipt_sha256"]=_hash(r[key])
        graph=build_full_influence_graph(r,z,a)
        self.assertIn((key,"support"),graph["component_by_member_role"])
        self.assertIn((key,"resistance"),graph["component_by_member_role"])
        out=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
        self.assertFalse(out["complete_method_qualifications_verified"])
        self.assertFalse(out["complete_fusion_impact_closure_verified"])
        self.assertIn((key,"IMPULSE_INDEPENDENT_ROLE_OR_EXCLUSION_UNPROVED"),out["unresolved_relevant"])
    def test_stale_density_research_role_does_not_close_formal_fusion(self):
        from src.production.structure.full_fusion_audit import build_full_influence_graph
        r,z,a,_=self.fixture();key=("D1","b")
        r[key]["method"]="density"
        r[key]["research_auxiliary_role"]={"status":"CONDITIONAL_RESEARCH_DENSITY_AUXILIARY_ROLE_ONLY","research_auxiliary_direction":"support","formal_role_eligible":False}
        for m in z["child"]["member_proofs"]:
            if m["zone_id"]==key[1]:
                m["method"]="density";m["raw_receipt_sha256"]=_hash(r[key])
        graph=build_full_influence_graph(r,z,a)
        self.assertTrue(all((key,side) in graph["component_by_member_role"] for side in ("support","resistance")))
        out=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
        self.assertFalse(out["complete_method_qualifications_verified"]);self.assertFalse(out["complete_fusion_impact_closure_verified"])
        self.assertIn((key,"DENSITY_INDEPENDENT_FORMAL_ROLE_OR_EXCLUSION_UNPROVED"),out["unresolved_relevant"])
        # A stale exclusion label with no actual use cannot silently remove
        # influence either. This is a formal fusion-role proof guard only;
        # independent Ch29 neutral density obstacle semantics are unchanged.
        z["child"]["constituents"]=("a",);z["child"]["member_proofs"]=tuple(m for m in z["child"]["member_proofs"] if m["zone_id"]!="b")
        r[key]["disposition"]="EXCLUDED_THIS_CUTOFF"
        graph=build_full_influence_graph(r,z,a)
        self.assertNotIn(key,graph["exclusions"])
        self.assertTrue(all((key,side) in graph["component_by_member_role"] for side in ("support","resistance")))

    def test_near_unknown_and_ratings_competitor_and_omitted_verified_fail(self):
        for t,m,lo,hi,disp,role in (("D1","impulse_origin",10.5,10.6,"UNKNOWN","unknown"),
                ("MN","trendline",10.8,10.8,"UNKNOWN","unknown"),
                ("W1","channel",10.5,10.5,"VERIFIED_AUXILIARY","support")):
            r,z,a,raw=self.fixture();key=raw(t,"extra",m,lo,hi,disp,role)
            out=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
            self.assertFalse(out["complete_method_qualifications_verified"]);self.assertFalse(out["complete_fusion_impact_closure_verified"])
            self.assertIn(key,out["relevant_raw_keys"])
    def test_omitted_auxiliary_reasons_distinguish_missing_role_from_generic_omission(self):
        r,z,a,raw=self.fixture()
        cases=(("impulse_origin","UNKNOWN","IMPULSE_INDEPENDENT_ROLE_OR_EXCLUSION_UNPROVED"),
               ("density","VERIFIED_AUXILIARY","DENSITY_INDEPENDENT_FORMAL_ROLE_OR_EXCLUSION_UNPROVED"),
               ("channel","VERIFIED_AUXILIARY","UNRESOLVED_OR_OMITTED_RELEVANT_RAW_CANDIDATE"))
        expected=[]
        for i,(method,disposition,reason) in enumerate(cases):
            key=raw("D1",f"omit{i}",method,10.3,10.4,disposition,"unknown")
            expected.append((key,reason))
        out=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
        self.assertEqual(set(out["unresolved_relevant"]),set(expected))
        self.assertFalse(out["complete_method_qualifications_verified"])
        self.assertFalse(out["complete_fusion_impact_closure_verified"])
        self.assertEqual(out["exact_raw_exclusion_count"],0)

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
    def test_direct_MN_W1_local_ledger_dependency_not_transitive_upgraded_rating(self):
        # Exact hypothetical source-reviewed rows. W1 seed depends on MN
        # local ledger; the MN's own upgraded rating additionally depends
        # on a distant W1 row. The latter cannot affect W1 seed rating.
        from src.production.structure.decision_impact import build_decision_influence_graph
        r,z,a,raw=self.fixture()
        c=raw("MN","direct","horizontal",10.8,10.9,"VERIFIED_HORIZONTAL")
        far=raw("W1","far","trendline",11.5,11.6,"UNKNOWN","unknown")
        def make(id,key,verified=True,rating=True):
            rr=r[key]
            z[id]={"timeframe":key[0],"kind":"support","bounds":rr["geometry"],"constituents":(key[1],),"actual_parent_id":None,
                "member_proofs":({"zone_id":key[1],"method":rr["method"],"status":"VERIFIED" if verified else "UNKNOWN",
                    "role":"support","reason":None if verified else "MEMBER_ROLE_UNVERIFIED","raw_receipt_sha256":_hash(rr)},),
                "all_actual_members_verified":verified,"local_ledger_verified":verified,"local_rating_exact":verified,"parent_rating_exact":rating}
        make("counterpart",c,True,False);make("far_actual",far,False,False)
        g=build_decision_influence_graph(r,z,a);by=g["component_by_member_role"]
        seed=by[(("W1","c"),"support")];direct=by[(c,"support")];outer=by[(far,"support")]
        self.assertIn(direct,g["adjacency"][seed]);self.assertIn(outer,g["adjacency"][direct])
        self.assertNotIn(outer,g["adjacency"][seed])
        result=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
        self.assertIn(c,result["relevant_raw_keys"]);self.assertNotIn(far,result["relevant_raw_keys"])
        self.assertIn((far,"MEMBER_ROLE_UNVERIFIED"),result["unresolved_outside_scope"])
        self.assertNotIn("counterpart",result["incomplete_relevant_actual_clusters"])
        self.assertTrue(result["complete_fusion_impact_closure_verified"])
        # A direct counterpart LOCAL failure remains a blocker.
        z["counterpart"]["local_ledger_verified"]=False
        result=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
        self.assertIn("counterpart",result["incomplete_relevant_actual_clusters"])
        self.assertFalse(result["complete_fusion_impact_closure_verified"])
        z["counterpart"]["local_ledger_verified"]=True
        # A parent seed's upgraded rating remains required.
        z["parent"]["parent_rating_exact"]=False
        self.assertFalse(audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)["complete_fusion_impact_closure_verified"])
        z["parent"]["parent_rating_exact"]=True
        # Same-period possible chain grows the D1 envelope until far W1
        # overlaps it. Far becomes a competing seed and blocks again.
        x=raw("D1","chain1","horizontal",10.9,11.0,"VERIFIED_HORIZONTAL");make("chain1",x)
        y=raw("D1","chain2","horizontal",11.5,11.6,"VERIFIED_HORIZONTAL");make("chain2",y)
        result=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
        self.assertIn(far,result["relevant_raw_keys"]);self.assertFalse(result["complete_fusion_impact_closure_verified"])
    def test_global_method_coverage_and_incomplete_relevant_actual_fusion_fail(self):
        r,z,a,_=self.fixture()
        self.assertFalse(audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=27)["complete_fusion_impact_closure_verified"])
        z["parent"]["local_ledger_verified"]=False
        out=audit_full_fusion_impact_scope(r,z,a,"child",raw_geometry_complete=True,method_result_count=28)
        self.assertTrue(out["complete_method_qualifications_verified"]);self.assertFalse(out["complete_fusion_impact_closure_verified"])
if __name__=="__main__":unittest.main()
