import unittest
from datetime import date,timedelta
import pandas as pd
import numpy as np
from src.research_simplified import hybrid_higher_context as ctx

class TestHigher(unittest.TestCase):
    def fixture(self,start='2023-01-01',end='2025-02-15'):
        t=pd.date_range(start,end,tz='UTC');i=np.arange(len(t));c=100+i*.05+np.sin(i/9)*2;o=c+np.cos(i/3)*.1
        return pd.DataFrame({'open':o,'high':np.maximum(o,c)+.5,'low':np.minimum(o,c)-.5,'close':c,'is_closed':True},index=t)
    def test_complete_groups_no_price_or_score_transport(self):
        f=self.fixture()
        r=ctx.run_synthetic(f,fixture_id='SYNTHETIC_NATIVE_GROUPS',scope_start='2023-01-01',scope_upper='2025-02-15',invalid_labels=[],captured_at='2025-02-16T00:05:00+00:00')
        self.assertEqual(r['evidence']['MN']['trailing_contiguous_groups'],25)
        self.assertEqual(r['evidence']['MN']['latest_nominal_completed_group'],'2025-01-31')
        self.assertEqual(r['evidence']['W1']['latest_nominal_completed_group'],'2025-02-09')
        self.assertFalse(r['score_transport_allowed'])
        self.assertIsNone(r['actual_source_capture_at'])
        self.assertTrue(all(x['formal_direction'] is None for x in r['evidence'].values()))
    def test_gap_and_bad_group_break_suffix(self):
        f=self.fixture('2024-01-01','2024-04-30').drop(pd.to_datetime(['2024-04-16','2024-04-23'],utc=True))
        r=ctx.run_synthetic(f,fixture_id='SYNTHETIC_NATIVE_GAP',scope_start='2024-01-01',scope_upper='2024-04-30',invalid_labels=['2024-04-23'],captured_at='2024-05-01T00:05:00+00:00')
        self.assertEqual(r['evidence']['MN']['trailing_contiguous_groups'],0)
        self.assertEqual(r['evidence']['MN']['missing_labels'],1)
        self.assertEqual(r['evidence']['MN']['invalid_labels'],1)
        self.assertEqual(r['evidence']['W1']['trailing_contiguous_groups'],0)
        self.assertIsNone(r['evidence']['D1']['direction'])
    def test_unregistered_rejected(self):
        with self.assertRaises(PermissionError):ctx.run_registered_current('G18',{})
if __name__=='__main__':unittest.main()
