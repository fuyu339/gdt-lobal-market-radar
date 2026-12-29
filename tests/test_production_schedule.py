from datetime import datetime, UTC
import unittest
from scripts.production_schedule_gate import scheduled_slot
class ScheduleTests(unittest.TestCase):
    def test_summer(self):
        self.assertTrue(scheduled_slot(datetime(2026,12,22,22,0,tzinfo=UTC)))
        self.assertFalse(scheduled_slot(datetime(2026,12,22,23,0,tzinfo=UTC)))
    def test_winter(self):
        self.assertTrue(scheduled_slot(datetime(2027,7,5,23,0,tzinfo=UTC)))
        self.assertFalse(scheduled_slot(datetime(2027,7,5,22,0,tzinfo=UTC)))
    def test_requires_timezone(self):
        with self.assertRaises(ValueError):scheduled_slot(datetime(2027,2,2,22,0))
