from datetime import datetime, UTC
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from scripts.production_daily_controller import main, recovery_slot

class DailyRecoveryTests(unittest.TestCase):
    def test_recovery_current_day_only_and_dst(self):
        now=datetime(2026,12,23,3,0,tzinfo=UTC)
        slot=recovery_slot("0 22 * * *",now,"2026-12-23")
        self.assertTrue(slot["recovery"])
        self.assertEqual(slot["status"],"DUE")
        self.assertEqual(slot["local_date"],"2026-12-23")
        with self.assertRaises(ValueError):recovery_slot("0 22 * * *",now,"2026-12-22")
        with self.assertRaises(ValueError):recovery_slot("0 23 * * *",now,"2026-12-23")
        with self.assertRaises(ValueError):recovery_slot("0 22 * * *",datetime(2026,12,22,20,tzinfo=UTC),"2026-12-23")
    def test_simulated_now_is_not_executable(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as cm:
            main(["--trigger-schedule","0 22 * * *","--now-utc","2026-12-22T22:01:00Z","--execute"])
        self.assertEqual(cm.exception.code,2)
    def test_due_blocked_nonzero_but_wrong_dst_skip_zero(self):
        # This engineering test must not require or inspect a real private
        # PROJECT_STATE. Supply a strictly blocked synthetic activation state
        # and exercise the actual check_activation function, rather than
        # mocking production eligibility or publishing private evidence.
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"PROJECT_STATE.json").write_text(json.dumps({"production":{
                "formal_acceptance":False,
                "private_automated_data_rights_verified":False,
            }}))
            for slot,expected in [("DUE",3),("SKIP_STALE",3),("SKIP_WRONG_DST_SLOT",0)]:
                stdout=StringIO()
                with patch("scripts.production_daily_controller.ROOT",root),patch("scripts.production_daily_controller.resolve_slot",return_value={"status":slot}),patch("scripts.production_daily_controller.subprocess.run",side_effect=AssertionError("blocked fixture must not launch production")) as proc,redirect_stdout(stdout):
                    code=main(["--trigger-schedule","0 22 * * *","--execute"])
                self.assertEqual(code,expected)
                result=json.loads(stdout.getvalue())
                self.assertEqual(result["status"],slot)
                self.assertEqual(set(result["blocking_reasons"]),{
                    "FORMAL_PRODUCTION_NOT_ACCEPTED",
                    "PRIVATE_AUTOMATED_DATA_PERMISSIONS_UNVERIFIED",
                    "PERSISTENT_PRIVATE_STORAGE_NOT_ATTESTED",
                })
                proc.assert_not_called()
