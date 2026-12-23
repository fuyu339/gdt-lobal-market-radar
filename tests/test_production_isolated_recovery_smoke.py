import unittest
from scripts.production_isolated_recovery_smoke import run
class IsolatedRecoverySmokeTests(unittest.TestCase):
    def test_fixture_sqlite_increment_retry_rollback_and_restore(self):
        r=run()
        self.assertFalse(r["formal_eligible"])
        self.assertEqual(r["real_incremental_status"],"NOT_RUN")
        self.assertEqual(r["incremented"]["counts"]["snapshots"],2)
        self.assertTrue(r["idempotence_verified"] and r["transaction_rollback_verified"] and r["restore_logical_equality"])
        self.assertTrue(r["explicit_synthetic_lane_rejected"] and r["ledger_pointer_recovery_no_duplicate"])
        self.assertEqual(r["incremented"]["mode"],"0o600")
