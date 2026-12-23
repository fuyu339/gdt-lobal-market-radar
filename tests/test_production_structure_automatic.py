import unittest,tempfile
from pathlib import Path
import numpy as np,pandas as pd
from src.production.structure.automatic import calculate_automatic_structure
from src.production.structure.calculation import METHODS
from src.production.structure.registry import ZoneRegistry

def frame(n=80):
    x=100+3*np.sin(np.arange(n)*.34)
    return pd.DataFrame(dict(open=x-.1,high=x+.8,low=x-.8,close=x+.1,is_closed=True),
                        index=pd.date_range("2020-01-01",periods=n,tz="UTC"))
class AutomaticStructureTests(unittest.TestCase):
    def test_all_method_reviews_and_calculation_gate(self):
        f=frame();frames={tf:f.copy() for tf in ("MN","W1","D1","H4")}
        r=calculate_automatic_structure(frames,f.index[-1])
        self.assertEqual(set(r["method_reviews"]["D1"]),set(METHODS))
        self.assertTrue(all(not v["independently_verified"] for tf in r["method_reviews"].values() for v in tf.values()))
        self.assertTrue(r["zones"]["D1"])
        self.assertFalse(r["formal_eligible"]);self.assertFalse(r["screen_eligible"])
        self.assertIn("H4",r["scores"])
    def test_prefix_future_perturbation(self):
        f=frame();frames={tf:f.copy() for tf in ("MN","W1","D1","H4")}
        cutoff=f.index[60];r=calculate_automatic_structure(frames,cutoff)
        for a in frames.values():a.loc[a.index>cutoff,["open","high","low","close"]]*=10
        q=calculate_automatic_structure(frames,cutoff)
        self.assertEqual(r["zones"],q["zones"])
        self.assertEqual(r["scores"],q["scores"])
        self.assertEqual(r["method_reviews"],q["method_reviews"])
    def test_missing_period_and_mechanical_gap_unknown(self):
        f=frame();f.iloc[-1,f.columns.get_indexer(["open","high","low","close"])]+=20.
        r=calculate_automatic_structure({"D1":f},f.index[-1])
        self.assertEqual(r["method_reviews"]["MN"]["horizontal"]["status"],"UNKNOWN")
        self.assertEqual(r["method_reviews"]["D1"]["gap"]["status"],"UNKNOWN")
        self.assertIn("MECHANICAL_GAP_REVIEW_MISSING",r["method_reviews"]["D1"]["gap"]["reasons"])
        self.assertIsNone(r["attention"])
    def test_ohcl_candidates_all_seven_methods_in_isolated_fixtures(self):
        f=frame(100)
        r=calculate_automatic_structure({"D1":f},f.index[-1])
        for m in ("horizontal","density","impulse_origin","trendline","channel"):
            self.assertGreater(r["method_reviews"]["D1"][m]["candidate_count"],0,m)
        x=100+np.cumsum(np.random.default_rng(0).normal(0,.8,80))
        fib=pd.DataFrame(dict(open=x-.1,high=x+.8,low=x-.8,close=x+.1,is_closed=True),index=pd.date_range("2020-01-01",periods=80,tz="UTC"))
        result=calculate_automatic_structure({"D1":fib},fib.index[-1])
        self.assertGreater(result["method_reviews"]["D1"]["fibonacci"]["candidate_count"],0)
        f.iloc[-1,f.columns.get_indexer(["open","high","low","close"])]+=30.
        gap=calculate_automatic_structure({"D1":f},f.index[-1])
        self.assertGreater(gap["method_reviews"]["D1"]["gap"]["candidate_count"],0)
        self.assertEqual(gap["method_reviews"]["D1"]["gap"]["status"],"UNKNOWN")
        reviewed=calculate_automatic_structure({"D1":f},f.index[-1],
                    mechanical_gap_reviews={("D1",f.index[-1].isoformat()):{"nonmechanical_verified":True,"reference":"synthetic-review","known_at":f.index[-1]}})
        self.assertNotIn("MECHANICAL_GAP_REVIEW_MISSING",reviewed["method_reviews"]["D1"]["gap"]["reasons"])
        self.assertFalse(reviewed["formal_eligible"])
    def test_review_digest_mismatch_blocks(self):
        f=frame()
        with self.assertRaisesRegex(ValueError,"exact automatic"):
            calculate_automatic_structure({"D1":f},f.index[-1],reviewed_inputs={"method_review_digest":"wrong"})
    def test_candidate_registry_actual_known_at(self):
        f=frame();frames={"D1":f};cutoff=f.index[-1];known=cutoff+pd.Timedelta(days=1)
        with tempfile.TemporaryDirectory() as d:
            with ZoneRegistry(Path(d)/"candidate.sqlite") as reg:
                r=calculate_automatic_structure(frames,cutoff,registry=reg,registry_scope="synthetic",known_at=known)
                self.assertTrue(r["registry_batch_id"])
                self.assertIsNone(reg.as_of("synthetic",cutoff))
                self.assertFalse(reg.as_of("synthetic",known)["formal_eligible"])
if __name__=="__main__":unittest.main()
