"""Dispatch isolation only, no market or repeated shape calculation."""
import unittest
from unittest.mock import patch
from pathlib import Path
from src.research_simplified import hybrid_private_report as report
from src.research_simplified import hybrid_owner_scan as scan

class FourPeriodBatch(unittest.TestCase):
    def test_exact_independent_dispatch(self):
        scopes=[('G18',p) for p in ('MN','W1','D1','H4')]
        def observe(requested,reader,output,*,synthetic):
            self.assertTrue(synthetic)
            self.assertEqual(report._validate_batch_scopes(requested,synthetic=True),tuple(scopes))
            return [reader(a,p) for a,p in requested]
        root=Path('/unused')
        with patch.object(report,'_batch',side_effect=observe),patch.object(scan,'run_synthetic_owner',side_effect=['day','hour']) as low,patch.object(scan,'run_synthetic_weekly_owner',return_value='week') as week,patch.object(scan,'run_synthetic_monthly_owner',return_value='month') as month:
            self.assertEqual(report.write_synthetic_owner_batch(root,scopes,'unused'),['month','week','day','hour'])
            month.assert_called_once_with(root,'G18',return_private_details=True)
            week.assert_called_once_with(root,'G18',return_private_details=True)
            self.assertEqual([c.args for c in low.call_args_list],[(root,'G18','D1'),(root,'G18','H4')])
    def test_real_upper_periods_remain_unadmitted(self):
        for p in ('MN','W1'):
            with self.assertRaisesRegex(ValueError,'REPORT_BATCH_SCOPE_NOT_REGISTERED'):
                report._validate_batch_scopes([('G18',p)])
        with self.assertRaisesRegex(ValueError,'REPORT_BATCH_SCOPE_DUPLICATE'):
            report._validate_batch_scopes([('G18','MN'),('G18','MN')],synthetic=True)

if __name__=='__main__':unittest.main()
