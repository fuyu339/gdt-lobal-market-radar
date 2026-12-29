import unittest
from dataclasses import replace
import pandas as pd
from src.production.structure import ProductionZone,Reaction
from src.production.structure.calculation import ReviewedPeriod,ReviewedMethodEvidence,calculate_reviewed_structure,METHODS

class ReviewedCalculationTests(unittest.TestCase):
    def fixture(self):
        idx=pd.date_range("2025-01-01",periods=30,tz="UTC")
        f=pd.DataFrame(dict(open=100.,high=101.,low=99.,close=100.,is_closed=True),index=idx)
        periods={};evidence={}
        for tf in ("MN","W1","D1","H4"):
            periods[tf]=ReviewedPeriod(tf,f,2., "UP", 80.,80.,80.,METHODS,"synthetic-only",True,"synthetic-R")
            rr=tuple(Reaction(idx[i],idx[i+2],idx[i+3],i,i+2,i+3,1.6,"CONFIRMED") for i in (3,10))
            ids=("same-market-event","event-"+tf)
            z=ProductionZone(tf+"-1",tf,"support",99.5,100.5,(idx[3],idx[10]),idx[12],idx[12],12,12,2,1.6,reactions=rr,last_test_at=idx[10])
            evidence[tf]=[ReviewedMethodEvidence(z,"horizontal","fixture-horizontal",True,ids,True),
                          ReviewedMethodEvidence(replace(z,zone_id=tf+"-2"),"density","fixture-density",True,ids,True)]
        return idx[-1],periods,evidence
    def test_exact_multiperiod_scores_and_duplicate_reaction(self):
        t,p,e=self.fixture()
        r=calculate_reviewed_structure(p,e,t)
        self.assertTrue(r["calculation_complete"])
        self.assertFalse(r["formal_eligible"])
        self.assertEqual(r["zones"]["MN"][0].zone_stars,5.)
        self.assertEqual(r["zones"]["MN"][0].test_count,2)
        self.assertEqual(r["zones"]["D1"][0].parent_stars,5.)
        self.assertEqual(r["scores"]["D1"]["T"],68.)
        self.assertAlmostEqual(r["scores"]["D1"]["S"],84.4)
        self.assertAlmostEqual(r["attention"],92.4)
        p["H4"]=replace(p["H4"],structure_strength=0,slope_strength=0,retracement_strength=0)
        self.assertAlmostEqual(calculate_reviewed_structure(p,e,t)["attention"],92.4)
        p["W1"]=replace(p["W1"],direction="DOWN")
        self.assertEqual(calculate_reviewed_structure(p,e,t)["attention"],64.)
    def test_two_same_crossperiod_events_no_double_count(self):
        t,p,e=self.fixture()
        e["MN"]=[replace(a,reaction_ids=("one","two")) for a in e["MN"]]
        e["W1"]=[replace(a,reaction_ids=("one","two")) for a in e["W1"]]
        self.assertEqual(calculate_reviewed_structure(p,e,t)["zones"]["MN"][0].zone_stars,4.5)
    def test_impulse_completion_pending_blocks_even_supplied_flags(self):
        t,p,e=self.fixture()
        e["D1"][1]=replace(e["D1"][1],method="impulse_origin")
        with self.assertRaisesRegex(ValueError,"IMPULSE_COMPLETION_AND_POSITION_PROOF_UNVERIFIED"):calculate_reviewed_structure(p,e,t)
        t,p,e=self.fixture()
        e["D1"][1]=replace(e["D1"][1],zone=replace(e["D1"][1].zone,evidence_types=("impulse_origin",)))
        with self.assertRaisesRegex(ValueError,"IMPULSE_COMPLETION_AND_POSITION_PROOF_UNVERIFIED"):calculate_reviewed_structure(p,e,t)
    def test_incomplete_method_and_future_block(self):
        t,p,e=self.fixture()
        p["MN"]=replace(p["MN"],complete_methods=METHODS[:-1])
        with self.assertRaises(ValueError):calculate_reviewed_structure(p,e,t)
        t,p,e=self.fixture()
        e["D1"][0]=replace(e["D1"][0],zone=replace(e["D1"][0].zone,confirmed_at=t+pd.Timedelta(days=1)))
        with self.assertRaises(ValueError):calculate_reviewed_structure(p,e,t)
if __name__=="__main__":unittest.main()
