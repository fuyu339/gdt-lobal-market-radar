"""Positive synthetic technical components, not approved market opportunity."""
import unittest
from src.production.integration.synthetic_scenarios import run_scenario
from src.production.costs import contains_synthetic_evidence


class SyntheticScenarioTests(unittest.TestCase):
    def test_generated_raw_pattern_and_confirmation_keep_formal_gate(self):
        r=run_scenario(confirm_extra_atr=.6,gapless_approach=True)
        self.assertTrue(r["scenario_gapless_approach"])
        self.assertEqual(r["status"],"PARTIAL")
        self.assertTrue(contains_synthetic_evidence(r))
        self.assertFalse(r["formal_eligible"])
        self.assertEqual(r["market_data_rows"],0)
        self.assertEqual(r["data_receipt"]["synthetic_gate"]["checks_passed"],5)
        self.assertFalse(r["synthetic_contract"]["production_entitlement"])
        self.assertEqual(r["synthetic_contract"]["source_id"],"SYNTHETIC_CONTINUOUS_4H")
        self.assertIn("none:",r["synthetic_contract"]["corporate_actions"])
        self.assertTrue(all(r["synthetic_contract"]["quote_checks"].values()))
        self.assertTrue(r["synthetic_contract"]["independent_quote_audit"]["verified"])
        self.assertTrue(r["data_receipt"]["independent_calendar_audit"]["verified"])
        self.assertTrue(r["simulated_quote_receipt"]["first_after_confirmation_matches_calendar"])
        self.assertEqual(r["pa_core"]["pattern"],"PINBAR")
        self.assertEqual(r["pa_core"]["B_pass"],"TRUE")
        self.assertNotEqual(r["pa_core"]["eligible"],"TRUE")
        for key in ("approach","p_body","s_candle","trigger","confirm"):
            self.assertTrue(r["g_core"]["gates"][key],key)
        self.assertEqual(r["actual_strategy_adapter_status"],"NOT_RUN")
        self.assertIsNone(r["rows"][0]["eligible"])
        self.assertIsNone(r["rows"][0]["rank_score"])
        self.assertEqual(set(r["board_counts"].values()),{0})
        self.assertNotEqual(r["g_core"]["eligible"],True)
        self.assertFalse(r["candidate_bridge"]["formal_eligible"])
        self.assertFalse(r["candidate_bridge"]["plans"])
        self.assertTrue(any(c["pattern"]=="PINBAR" and c["B_strict"] for c in r["candidate_bridge"]["pa_components"]))
        self.assertTrue(any(c["path"]=="G1" and c["trigger"] and c["confirm"] for c in r["candidate_bridge"]["g_components"]))


if __name__=="__main__":
    unittest.main()
