import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scripts.production_daily_controller import RunLedger,atomic_json

class LedgerCrashTests(unittest.TestCase):
    def test_crash_after_finished_before_marker_recovers_without_duplicate(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);a=RunLedger(p);attempt,status=a.begin("2026-12-23","slot")
            self.assertEqual(status,"STARTED")
            def outage(path,data):
                if path.name=="completed.json":raise OSError("simulated crash after durable receipt")
                return atomic_json(path,data)
            with patch("scripts.production_daily_controller.atomic_json",side_effect=outage):
                with self.assertRaises(OSError):a.finish(attempt,"COMPLETED",{"toy":True})
            finished=json.loads((attempt/"finished.json").read_text())
            self.assertFalse((p/"latest-success.json").exists())
            b=RunLedger(p);self.assertEqual(b.begin("2026-12-23","slot"),(None,"ALREADY_COMPLETED"))
            self.assertEqual(json.loads((p/"latest-success.json").read_text()),finished)
            self.assertEqual(len(list((attempt.parent).iterdir())),1)
    def test_crash_after_marker_and_old_repair_does_not_regress_latest(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);a=RunLedger(p);attempt,_=a.begin("2026-12-23","slot")
            def outage(path,data):
                if path.name=="latest-success.json":raise OSError("pointer only")
                return atomic_json(path,data)
            with patch("scripts.production_daily_controller.atomic_json",side_effect=outage):
                with self.assertRaises(OSError):a.finish(attempt,"COMPLETED",{"toy":True})
            b=RunLedger(p);self.assertEqual(b.begin("2026-12-23","slot"),(None,"ALREADY_COMPLETED"))
            c=RunLedger(p);new,_=c.begin("2026-12-24","slot2");c.finish(new,"COMPLETED",{"toy":True})
            before=(p/"latest-success.json").read_bytes()
            self.assertEqual(RunLedger(p).begin("2026-12-23","slot"),(None,"ALREADY_COMPLETED"))
            self.assertEqual((p/"latest-success.json").read_bytes(),before)
    def test_wrong_attempt_unfinished_and_tampered_marker_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);a=RunLedger(p);attempt,_=a.begin("2026-12-23","slot")
            with self.assertRaises(RuntimeError):a.finish(attempt.parent/"fake","COMPLETED",{})
            self.assertEqual(a.begin("2026-12-24","slot2"),(None,"ACTIVE_OR_ORPHAN_LOCK"))
            a.release() # simulates operator removed lock but no terminal receipt
            self.assertEqual(RunLedger(p).begin("2026-12-23","slot"),(None,"UNFINISHED_ATTEMPT_REQUIRES_REVIEW"))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);a=RunLedger(p);attempt,_=a.begin("2026-12-23","slot");a.finish(attempt,"COMPLETED",{"toy":True})
            marker=attempt.parent.parent/"completed.json"
            tampered=json.loads(marker.read_text());tampered["attempt_id"]="not-original"
            atomic_json(marker,tampered)
            self.assertEqual(RunLedger(p).begin("2026-12-23","slot"),(None,"LEDGER_INTEGRITY_UNVERIFIED"))
    def test_ledger_day_directory_symlink_is_blocked(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as outside:
            p=Path(d);(p/"days").symlink_to(Path(outside),target_is_directory=True)
            self.assertEqual(RunLedger(p).begin("2026-12-23","slot"),(None,"LEDGER_INTEGRITY_UNVERIFIED"))
            self.assertEqual(list(Path(outside).iterdir()),[])
