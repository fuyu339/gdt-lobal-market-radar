import unittest
from dataclasses import replace,asdict
from test_production_structure_event_identity import nested_synthetic_frames
from src.production.structure.automatic import calculate_automatic_structure
from src.production.structure.reviewer import review_automatic_structure,digest

class IndependentReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f,fin,cut=nested_synthetic_frames()
        cls.frames={t:x.assign(instrument_id='SYNTH') for t,x in f.items()}
        cls.fin=fin.assign(instrument_id='SYNTH');cls.cut=cut
        cls.det=calculate_automatic_structure(cls.frames,cut,event_frame=cls.fin,include_raw_evidence=True)
    def review(self,det=None,fin=None):
        return review_automatic_structure(self.frames,self.cut,instrument_id='SYNTH',event_frame=self.fin if fin is None else fin,detected=self.det if det is None else det)
    def test_positive_geometry_not_complete_obstacles(self):
        x=self.review();self.assertTrue(x.proof_bound())
        self.assertEqual(len(x.method_results),28)
        self.assertTrue(x.raw_geometry_complete)
        self.assertTrue(all(r[-1] is True for r in x.method_results))
        self.assertGreater(sum(r[2]=='GEOMETRY_MATCH' and r[4]>0 for r in x.method_results),0)
        self.assertFalse(x.obstacle_set_verified)
        self.assertTrue(x.verified_horizontal_obstacles)
        self.assertTrue(x.verified_exclusions)
        self.assertEqual(len(x.candidate_receipts),sum(row[4] for row in x.method_results))
        self.assertTrue(any(r["disposition"]=="EXCLUDED_THIS_CUTOFF" and r["basis"]=="TESTING" for r in x.candidate_receipts))
        self.assertTrue(any(r["method"]=="density" and r["disposition"]=="VERIFIED_AUXILIARY" and r["current_role"]=="both" for r in x.candidate_receipts))
        self.assertFalse(replace(x,candidate_receipts=()).proof_bound())
        dynamic=[r for r in x.candidate_receipts if r["method"] in ("trendline","channel")]
        self.assertTrue(dynamic)
        self.assertFalse(any(r["disposition"]=="EXCLUDED_THIS_CUTOFF" for r in dynamic))
        self.assertTrue(any(r["disposition"]=="UNKNOWN" and any("BREAK" in p[0] for p in r["dynamic_role_audit"]["event_path"]) for r in dynamic))
        for r in dynamic:
            self.assertIsNotNone(r["dynamic_role_audit"])
            if r["disposition"]=="VERIFIED_AUXILIARY":
                self.assertTrue(all(r["reaction_event_ids"]))
                self.assertEqual(len(r["reaction_event_ids"]),len(set(r["reaction_event_ids"])))
                self.assertEqual(len(r["reaction_event_ids"]),len(r["reaction_roles"]))
                if r["method"]=="channel":self.assertNotEqual(r["reaction_roles"][0],r["current_role"])
        complete=[r for r in x.candidate_receipts if r["disposition"]=="VERIFIED_HORIZONTAL" and len(r["reaction_ledger"])>5]
        self.assertTrue(complete,"long reaction ledger must be verified, not truncated to five")
        self.assertTrue(all(len(r["reaction_event_ids"])==len(r["reaction_ledger"]) and all(r["reaction_event_ids"]) for r in complete))
        self.assertTrue(x.unresolved_obstacle_candidates)
        self.assertEqual(x.obstacle_interval(-1,1)["status"],"UNKNOWN")
        b=x.unresolved_obstacle_candidates[0]
        self.assertEqual(x.obstacle_interval(b[4]-.01,b[5]+.01)["reason"],"UNRESOLVED_NEAR_BARRIER")
        self.assertFalse(replace(x,verified_exclusions=()).proof_bound())
        self.assertFalse(replace(x,obstacle_set_verified=True).proof_bound())
        self.assertFalse(replace(x,formal_eligible=True).proof_bound())
    def test_source_nesting_mismatch_demotes_affected_evidence(self):
        fin=self.fin.copy()
        j=self.frames["D1"].index[-10]
        fin.loc[j,"high"]+=50.
        r=self.review(fin=fin)
        self.assertFalse(r.raw_geometry_complete)
        self.assertFalse(any(x[0]=="D1" for x in r.verified_horizontal_obstacles+r.verified_auxiliary_obstacles+r.verified_exclusions))
        self.assertTrue(any("SOURCE_NESTING_MISMATCH" in x for x in r.unresolved))
    def test_crossasset_rejected(self):
        with self.assertRaisesRegex(ValueError,"cross-asset"):
            self.review(fin=self.fin.assign(instrument_id='OTHER'))
    def test_missing_and_duplicate_evidence(self):
        d={**self.det,"raw_method_evidence":{t:dict(m) for t,m in self.det["raw_method_evidence"].items()}}
        del d["raw_method_evidence"]["MN"]["gap"]
        with self.assertRaisesRegex(ValueError,"missing method"):
            self.review(d)
        d["raw_method_evidence"]["MN"]["gap"]=()
        z=d["raw_method_evidence"]["MN"]["horizontal"][0]
        d["raw_method_evidence"]["MN"]["horizontal"]+=(z,)
        r=next(r for r in self.review(d).method_results if r[:2]==("MN","horizontal"))
        self.assertEqual(r[2],"UNKNOWN");self.assertIn("DUPLICATE_ID",r[5])
    def test_independent_role_rejects_rehashed_reaction_tamper(self):
        d={**self.det,"raw_method_evidence":{t:dict(m) for t,m in self.det["raw_method_evidence"].items()},
           "method_reviews":{t:{k:dict(v) for k,v in m.items()} for t,m in self.det["method_reviews"].items()}}
        records=list(d["raw_method_evidence"]["MN"]["horizontal"])
        i=next(i for i,z in enumerate(records) if z.reactions)
        z=records[i];r=z.reactions[0]
        records[i]=replace(z,reactions=(replace(r,reaction_atr=r.reaction_atr+.123),)+z.reactions[1:])
        d["raw_method_evidence"]["MN"]["horizontal"]=tuple(records)
        d["method_reviews"]["MN"]["horizontal"]["candidate_digest"]=digest([asdict(x) for x in records])
        row=next(x for x in self.review(d).method_results if x[:2]==("MN","horizontal"))
        self.assertIn("ROLE_LIFECYCLE_MISMATCH",row[5])
        self.assertNotIn("DETECTOR_DIGEST_MISMATCH",row[5],"independent oracle, not just hash comparison")
    def test_rehashed_auxiliary_identity_time_and_raw_qualification_rejected(self):
        d={**self.det,"raw_method_evidence":{t:dict(m) for t,m in self.det["raw_method_evidence"].items()},
           "method_reviews":{t:{k:dict(v) for k,v in m.items()} for t,m in self.det["method_reviews"].items()}}
        tf=next(t for t,m in d["raw_method_evidence"].items() if any(z.confirmed_idx<len(self.frames[t])-1 for z in m["impulse_origin"]))
        records=list(d["raw_method_evidence"][tf]["impulse_origin"])
        i=next(i for i,z in enumerate(records) if z.confirmed_idx<len(self.frames[tf])-1)
        z=records[i];late=z.confirmed_idx+1
        records[i]=replace(z,zone_id="FORGED_ID",created_idx=late,confirmed_idx=late,
                           created_at=self.frames[tf].index[late],confirmed_at=self.frames[tf].index[late],active=True,zone_stars=5.)
        d["raw_method_evidence"][tf]["impulse_origin"]=tuple(records)
        d["method_reviews"][tf]["impulse_origin"]["candidate_digest"]=digest([asdict(x) for x in records])
        review=self.review(d);row=next(x for x in review.method_results if x[:2]==(tf,"impulse_origin"))
        self.assertFalse(review.raw_geometry_complete)
        for defect in ("AUXILIARY_ID_MISMATCH","AUXILIARY_AVAILABILITY_MISMATCH","AUXILIARY_RAW_STATE_MISMATCH"):
            self.assertIn(defect,row[5])
        self.assertNotIn("DETECTOR_DIGEST_MISMATCH",row[5])
    def test_future_tamper_rejected(self):
        d={**self.det,"raw_method_evidence":{t:dict(m) for t,m in self.det["raw_method_evidence"].items()}}
        z=d["raw_method_evidence"]["MN"]["horizontal"][0]
        d["raw_method_evidence"]["MN"]["horizontal"]=(replace(z,confirmed_at=self.cut+__import__('pandas').Timedelta(days=1)),)+d["raw_method_evidence"]["MN"]["horizontal"][1:]
        r=next(r for r in self.review(d).method_results if r[:2]==("MN","horizontal"))
        self.assertEqual(r[2],"UNKNOWN");self.assertIn("RAW_EVIDENCE_INVALID",r[5])
if __name__=="__main__":unittest.main()
