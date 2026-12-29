import unittest
from datetime import date, timedelta
from src.research_simplified.hybrid_daily_gate import target_utc
from src.research_simplified.hybrid_schedule_audit import validate_timing,audit


def receipt(day, *, lane="SYNTHETIC", status="PUBLISHED_READBACK_VERIFIED"):
    t=target_utc(day)
    return {"report_day":day.isoformat(),"run_id":"FIXTURE-"+day.isoformat(),
            "planned_target_utc":t.isoformat(),"started_utc":(t+timedelta(seconds=13)).isoformat(),
            "finished_utc":(t+timedelta(seconds=29)).isoformat(),
            "publication_readback_utc": (t+timedelta(seconds=45)).isoformat() if status=="PUBLISHED_READBACK_VERIFIED" else None,
            "status":status,"lane":lane,"receipt_sha256":"a"*64}


class TimingAcceptance(unittest.TestCase):
    def test_timing_not_scheduler(self):
        row=receipt(date(2025,4,6))
        res=validate_timing(row)
        self.assertEqual((res["start_offset_seconds"],res["work_interval_seconds"],res["publication_confirmed_delay_seconds"]),(13,16,45))
        with self.assertRaises(ValueError):
            validate_timing(row | {"publication_readback_utc":row["planned_target_utc"]})
        with self.assertRaises(ValueError):
            validate_timing(row | {"status":"PUBLICATION_UNCONFIRMED"})
        failed=receipt(date(2025,4,6),status="SCAN_FAILED")
        self.assertIsNone(validate_timing(failed)["publication_confirmed_delay_seconds"])

    def test_no_false_acceptance(self):
        end=date(2025,4,8)
        rows=[receipt(end-timedelta(days=i)) for i in range(30)]
        self.assertEqual(audit(rows,through=end,independently_verify=lambda _:True)["verified_consecutive_days"],0)
        mock=[r | {"lane":"ACTUAL"} for r in rows] # mocked external verifier, not actual
        self.assertEqual(audit(mock,through=end)["initial_7_days"],"NOT_PROVEN")
        result=audit(mock,through=end,independently_verify=lambda _:True)
        self.assertEqual((result["initial_7_days"],result["long_term_30_days"]),("PASS","PASS"))
        self.assertEqual(audit(mock[:4]+mock[5:],through=end,independently_verify=lambda _:True)["verified_consecutive_days"],4)
        duplicate=mock[0] | {"run_id":"FIXTURE-DUPLICATE"}
        with self.assertRaises(ValueError):
            audit(mock+[duplicate],through=end,independently_verify=lambda _:True)
