import unittest
import numpy as np
import pandas as pd
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_multiperiod_context import evaluate

class TestMultiCurrent(unittest.TestCase):
    def data(self,labels):
        c=100+np.arange(len(labels))*.1+np.sin(np.arange(len(labels))/8)
        return pd.DataFrame(dict(open=c,high=c+.6,low=c-.6,close=c+.1,is_closed=True),index=labels)

    def run_case(self,daily,**overrides):
        h4=self.data(pd.date_range(end='2026-12-26 08:00',periods=250,freq='4h',tz='UTC'))
        d=dict(frame=daily,frame_sha256=_frame_digest(daily)[1],asset='G18',period='D1',
               captured_at='2026-12-28T03:02:00Z',scope_start='2025-11-01',scope_upper='2026-12-27',
               invalid_labels=[],receipt_sha256s=['a'*64])
        d.update(overrides)
        return evaluate(d,asset='G18',execution_period='H4',execution_frame=h4,
                        execution_frame_sha=_frame_digest(h4)[1],execution_capture_at='2026-12-26T12:02:00Z',
                        analysis_at='2026-12-28T03:04:00Z',synthetic=True)

    def test_actual_clock_separate_and_future_daily_excluded(self):
        f=self.data(pd.date_range('2025-11-01','2026-12-27',tz='UTC'))
        out=self.run_case(f)
        self.assertEqual(out['daily_expected_label'],'2026-12-25')
        self.assertEqual(out['daily_source_last_label'],'2026-12-25')
        self.assertEqual(out['evidence']['D1']['trailing_end'],'2026-12-25')
        self.assertEqual(out['evidence']['W1']['latest_nominal_completed_group'],'2026-12-20')
        self.assertEqual(out['evidence']['MN']['latest_nominal_completed_group'],'2026-11-30')
        self.assertEqual(out['evidence']['H4']['execution_context_only'],True)
        self.assertFalse(out['score_transport_allowed'])
        self.assertIsNone(out['historical_actual_known_at'])
        trimmed=f.loc[:'2026-12-25']
        self.assertEqual(out['evidence'],self.run_case(trimmed)['evidence'])

    def test_missing_and_binding(self):
        f=self.data(pd.date_range('2025-11-01','2026-12-24',tz='UTC'))
        out=self.run_case(f,scope_upper='2026-12-25')
        self.assertTrue(out['daily_missing_expected'])
        self.assertIsNone(out['evidence']['D1']['direction'])
        self.assertEqual(out['evidence']['D1']['reason'],'EXPECTED_DAILY_LABEL_UNVERIFIED_AS_OF_H4_CLOSE')
        self.assertFalse(out['score_transport_allowed'])
        with self.assertRaises(ValueError):self.run_case(f,asset='G19')
        with self.assertRaises(ValueError):self.run_case(f,frame_sha256='b'*64)
        with self.assertRaises(ValueError):self.run_case(f,captured_at='2026-12-29T03:02:00Z')

    def test_source_envelope_and_stale_completed_higher_group(self):
        f=self.data(pd.date_range('2025-11-01','2026-12-27',tz='UTC'))
        # A digest-valid row outside the declared source scope is not licensed
        # or captured evidence for an H4 current-context calculation.
        with self.assertRaisesRegex(ValueError,'MULTIPERIOD_DAILY_LABEL_SCOPE'):
            self.run_case(f,scope_upper='2026-12-24')
        with self.assertRaisesRegex(ValueError,'MULTIPERIOD_DAILY_LABEL_SCOPE'):
            self.run_case(f,invalid_labels=['2026-12-27'])
        with self.assertRaisesRegex(ValueError,'MULTIPERIOD_DECLARED_DAILY_SCOPE'):
            self.run_case(f,scope_upper='2026-12-28')
        # Old complete weekly/monthly groups cannot stand in for latest
        # completed groups required at the actual H4 nominal closing boundary.
        f=f.loc[:'2026-10-31']
        result=self.run_case(f,scope_upper='2026-10-31')
        self.assertTrue(result['daily_missing_expected'])
        self.assertIsNone(result['evidence']['W1']['direction'])
        self.assertIsNone(result['evidence']['MN']['direction'])
        self.assertEqual(result['evidence']['W1']['reason'],'EXPECTED_COMPLETED_HIGHER_GROUP_UNPROVED')
        self.assertEqual(result['evidence']['MN']['reason'],'EXPECTED_COMPLETED_HIGHER_GROUP_UNPROVED')
        self.assertEqual(result['evidence']['W1']['latest_nominal_completed_group'],'2026-10-25')
        self.assertEqual(result['evidence']['MN']['latest_nominal_completed_group'],'2026-10-31')
        self.assertFalse(result['score_transport_allowed'])
