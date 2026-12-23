import unittest
from src.production.structure.full_fusion_audit import audit_full_fused_candidate_roles
from src.production.structure.fusion_audit import _hash

class FullFusionAuditTests(unittest.TestCase):
    def test_actual_membership_full_ledger_and_neutral_density_gate(self):
        from test_production_structure_reviewer import IndependentReviewTests as T
        T.setUpClass()
        r=audit_full_fused_candidate_roles(T.frames,T.fin,T.cut,T.det,instrument_id="SYNTH")
        self.assertEqual(r["proof_sha256"],_hash({k:v for k,v in r.items() if k!="proof_sha256"}))
        self.assertEqual(set(r["rows"]),{z.zone_id for zs in T.det["zones"].values() for z in zs})
        rows=list(r["rows"].values());self.assertTrue(rows)
        self.assertTrue(any(x["all_actual_members_verified"] for x in rows))
        self.assertTrue(any(m.get("reason")=="DENSITY_NEUTRAL_NOT_DIRECTIONAL_SR" for x in rows for m in x["member_proofs"]))
        for x in rows:
            self.assertEqual(set(x["constituents"]),{m["zone_id"] for m in x["member_proofs"]})
            if x["local_ledger_verified"]:
                self.assertTrue(x["all_actual_members_verified"])
                self.assertEqual(len({e[0] for e in x["full_event_ledger"]}),x["full_test_count"])
            if x["parent_link_exact"]:
                self.assertTrue(x["local_ledger_verified"])
                if x["independent_parent_id"] is not None:self.assertTrue(r["rows"][x["independent_parent_id"]]["parent_rating_exact"])
        self.assertFalse(r["formal_eligible"]);self.assertFalse(r["obstacle_set_verified"])
    def test_conditional_max_rating_uses_unique_events_not_complete_scope(self):
        from src.production.structure.full_fusion_audit import _conditional_max_rating_pair
        from types import SimpleNamespace
        import pandas as pd
        cut=pd.Timestamp("2024-12-31T20:00Z")
        ev=lambda date,mag:SimpleNamespace(anchor_at=pd.Timestamp(date),reaction_atr=mag)
        e1=ev("2022-12-31T20:00Z",2.0)
        e2=ev("2024-02-29T20:00Z",2.0)
        e3=ev("2024-11-30T20:00Z",1.4)
        a=dict(timeframe="MN",kind="support",bounds=(99.,101.),all_actual_members_verified=True,
               local_ledger_verified=True,local_rating_exact=True,full_event_ledger=(("a",str(e1.anchor_at),2.),("b",str(e2.anchor_at),2.)))
        b=dict(a,timeframe="W1",bounds=(100.,101.),full_event_ledger=(("b",str(e2.anchor_at),2.),("c",str(e3.anchor_at),1.4)))
        rows={"mn":a,"w":b,"unknown":dict(b,all_actual_members_verified=False)}
        ledgers={"mn":{"a":e1,"b":e2},"w":{"b":e2,"c":e3}}
        proof=_conditional_max_rating_pair("mn","w",rows,ledgers,cut)
        self.assertEqual(proof["deduplicated_event_count"],3)
        self.assertEqual(proof["recent_strong_event_ids"],("b",))
        self.assertEqual((proof["rating_floor"],proof["rating_ceiling"]),(5.,5.))
        self.assertFalse(proof["complete_fusion_impact_closure_verified"])
        self.assertFalse(proof["parent_choice_verified"])
        self.assertEqual(proof["proof_sha256"],_hash({k:v for k,v in proof.items() if k!="proof_sha256"}))
        # Repeated same market event alone cannot create a third test.
        self.assertIsNone(_conditional_max_rating_pair("mn","w",rows,dict(ledgers,w={"b":e2}),cut))
        self.assertIsNone(_conditional_max_rating_pair("mn","unknown",rows,dict(ledgers,unknown=ledgers["w"]),cut))
        self.assertIsNone(_conditional_max_rating_pair("mn","w",dict(rows,w=dict(b,bounds=(101.,102.))),ledgers,cut))
        stale=ev("2023-01-31T20:00Z",2.)
        self.assertIsNone(_conditional_max_rating_pair("mn","w",rows,{"mn":{"a":e1,"b":stale},"w":{"b":stale,"c":e3}},cut))
    def test_conditional_fixed_parent_rank_requires_strict_overlap_dominance(self):
        from src.production.structure.full_fusion_audit import _conditional_fixed_parent_rank
        import pandas as pd
        cut=pd.Timestamp("2024-12-31T20:00Z")
        child=dict(timeframe="D1",kind="support",bounds=(100.,101.),constituents=("c",),
             actual_parent_id="mn",local_ledger_verified=True,local_rating_exact=True)
        mn=dict(timeframe="MN",kind="support",bounds=(99.,102.),constituents=("m",),
                conditional_rating_max_verified=True,conditional_rating_max_witnesses=({"proof_sha256":"max"},))
        w=dict(timeframe="W1",kind="support",bounds=(100.25,101.25),constituents=("w",),local_ledger_verified=False)
        rows={"child":child,"mn":mn,"w":w}
        proof=_conditional_fixed_parent_rank("child","mn",rows,cut)
        self.assertEqual(len(proof["observed_overlapping_candidates"]),2)
        self.assertEqual(proof["parent_overlap"],1.)
        self.assertFalse(proof["unconditioned_parent_choice_verified"])
        self.assertFalse(proof["complete_fusion_impact_closure_verified"])
        self.assertIsNone(_conditional_fixed_parent_rank("child","mn",dict(rows,w=dict(w,bounds=(99.,102.))),cut))
        self.assertIsNone(_conditional_fixed_parent_rank("child","mn",dict(rows,mn=dict(mn,conditional_rating_max_verified=False)),cut))
if __name__=="__main__":unittest.main()
