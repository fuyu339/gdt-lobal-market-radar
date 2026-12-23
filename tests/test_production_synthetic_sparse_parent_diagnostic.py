"""Actual sparse raw plateau evidence, not a fabricated parent proof."""
import unittest
from src.production.integration.synthetic_sparse_parent_diagnostic import run

class SparseParentDiagnosticTests(unittest.TestCase):
    def test_distinct_contiguous_raw_episodes_and_per_period_availability(self):
        r=run()
        self.assertFalse(r["formal_eligible"])
        self.assertEqual(r["horizontal_members"],33)
        self.assertEqual(r["role_states"],{"MATCH":33})
        self.assertEqual(r["reaction_records"],94)
        episodes=r["cross_period_plateau_evidence"]
        self.assertEqual(len(episodes),6)
        self.assertTrue(all(x["contiguous"] and len(x["finest_times"])==2 for x in episodes))
        self.assertEqual(len({tuple(x["finest_times"]) for x in episodes}),6)
        self.assertEqual(sum({"MN","W1"}<=set(x["periods"]) for x in episodes),5)
        triple=[x for x in episodes if {"D1","W1","MN"}<=set(x["periods"])]
        self.assertEqual(len(triple),4)
        for x in triple:
            p=x["periods"]
            self.assertTrue(all(v["aggregate_exact"] for v in p.values()))
            self.assertEqual(p["D1"]["reaction_state"],"CONFIRMED")
            self.assertLess(p["D1"]["available_at"],p["W1"]["available_at"])
            self.assertLess(p["W1"]["available_at"],p["MN"]["available_at"])

if __name__=="__main__":unittest.main()
