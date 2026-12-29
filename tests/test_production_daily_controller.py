from datetime import datetime,UTC
from pathlib import Path
import json,tempfile,unittest
from scripts.production_daily_controller import RunLedger,resolve_slot,check_activation
class DailyControllerTests(unittest.TestCase):
    def test_dst_and_delayed_trigger(self):
        due=resolve_slot("0 22 * * *",datetime(2026,12,22,22,14,tzinfo=UTC))
        self.assertEqual(due["status"],"DUE");self.assertEqual(due["local_date"],"2026-12-23")
        self.assertEqual(resolve_slot("0 23 * * *",datetime(2026,12,22,23,14,tzinfo=UTC))["status"],"SKIP_WRONG_DST_SLOT")
        self.assertEqual(resolve_slot("0 23 * * *",datetime(2027,7,5,23,14,tzinfo=UTC))["status"],"DUE")
        self.assertEqual(resolve_slot("0 22 * * *",datetime(2026,12,23,2,tzinfo=UTC))["status"],"SKIP_STALE")
    def test_persistent_ledger_retry_and_no_duplicate(self):
        with tempfile.TemporaryDirectory() as d:
            a=RunLedger(d);attempt,status=a.begin("2026-12-23","nominal")
            self.assertEqual(status,"STARTED")
            other=RunLedger(d);self.assertEqual(other.begin("2026-12-23","nominal")[1],"ACTIVE_OR_ORPHAN_LOCK")
            a.finish(attempt,"BLOCKED",{"formal_status":"BLOCKED"})
            self.assertFalse((Path(d)/"latest-success.json").exists())
            b=RunLedger(d);attempt2,status=b.begin("2026-12-23","nominal")
            self.assertEqual(status,"STARTED");self.assertNotEqual(attempt,attempt2)
            b.finish(attempt2,"COMPLETED",{"run":"synthetic"})
            c=RunLedger(d);self.assertEqual(c.begin("2026-12-23","nominal")[1],"ALREADY_COMPLETED")
            original=(Path(d)/"latest-success.json").read_bytes()
            next_attempt,status=c.begin("2026-12-24","nominal");c.finish(next_attempt,"FAILED",{})
            self.assertEqual((Path(d)/"latest-success.json").read_bytes(),original)
            self.assertEqual(json.loads((attempt/"finished.json").read_text())["status"],"BLOCKED")
    def test_activation_fail_closed(self):
        self.assertEqual(len(check_activation({},False)),3)
        self.assertEqual(check_activation({"production":{"formal_acceptance":True,"private_automated_data_rights_verified":True}},True),[])
