import unittest
from src.collectors.twelve_higher_native_qa import compare_native_higher
class NativeHigher(unittest.TestCase):
 def test_one_week_exact_non_authoritative(self):
  d=[("2021-01-04","1","3","1","2"),("2021-01-05","2","4","1","3"),("2021-01-06","3","5","2","4"),("2021-01-07","4","6","3","5"),("2021-01-08","5","7","4","6")]
  r=compare_native_higher(d,[("2021-01-04","1","7","1","6")],"1week")
  self.assertEqual(r["models"]["W1_MON_LABEL"]["OHLC_all_exact"],1)
  self.assertFalse(r["formal_OHLC"]);self.assertFalse(r["source_calendar_authority"])
 def test_missing_weekday_never_filled(self):
  d=[("2021-01-04","1","3","1","2"),("2021-01-08","5","7","4","6")]
  r=compare_native_higher(d,[("2021-01-04","1","7","1","6")],"1week")
  self.assertEqual(r["models"]["W1_MON_LABEL"]["incomplete_civil_weekday_grid"],1)
 def test_locked_label_rejected(self):
  with self.assertRaisesRegex(ValueError,"NATIVE_DATE_SCOPE"):compare_native_higher([("2022-01-01","1","2","1","2")],[("2021-12-01","1","2","1","2")],"1month")
 def test_duplicate_not_accepted(self):
  with self.assertRaisesRegex(ValueError,"NATIVE_DATE_SCOPE"):compare_native_higher([("2021-01-04","1","2","1","2")]*2,[("2021-01-04","1","2","1","2")],"1week")
