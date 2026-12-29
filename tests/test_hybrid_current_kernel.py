import unittest
from datetime import datetime,timezone
import pandas as pd
import numpy as np
from src.research_simplified import hybrid_current_kernel as k

class TestKernel(unittest.TestCase):
    def fixture(self):
        i=np.arange(250)
        c=100+np.sin(i/5)*3+i/100
        o=c+np.cos(i/3)*0.1
        f=pd.DataFrame({'open':o,'high':np.maximum(o,c)+0.5,'low':np.minimum(o,c)-0.5,
                         'close':c,'is_closed':True},index=pd.date_range('2024-01-01',periods=250,tz='UTC'))
        return f
    def test_synthetic_actual_calculation(self):
        f=self.fixture()
        r=k.run_synthetic(f,fixture_id='SYNTHETIC_HYBRID_UNIT_250',captured_at='2024-12-01T00:00:00+00:00')
        self.assertEqual(r['lane'],'SYNTHETIC_ONLY')
        self.assertFalse(r['whole_market_scan'])
        self.assertIsNone(r['actual_capture_at'])
        self.assertEqual(r['strategy_results']['G3'],'NOT_RUN')
        self.assertEqual(r['M5'],'LOCKED')
        self.assertIn('horizontal|DETECTED',r['position_geometry_role_counts'])
        self.assertGreater(r['position_geometry_role_counts']['horizontal|DETECTED'],0)
        self.assertTrue(all(v['at_least70']==0 for v in (r['strategy_results']['G1'],r['strategy_results']['G2'])))
    def test_h4_pa_shape_current_only(self):
        # Fixed unit feature case, not a market fixture or positive-score search.
        f=self.fixture()
        f.index=pd.date_range('2024-01-01',periods=250,freq='4h',tz='UTC')
        f.iloc[-1]=[100.,100.3,97.,100.1,True]
        r=k.run_synthetic(f,fixture_id='SYNTHETIC_H4_PA_UNIT',captured_at='2024-03-01T00:00:00+00:00',period='H4')
        self.assertEqual(r['approach_counts']['PA|PINBAR|long|STANDARD_SHAPE'],1)
        self.assertEqual(r['strategy_results']['G1'],'NOT_RUN_REQUIRES_D1_ORIGIN')
        self.assertEqual(r['strategy_results']['G2'],'NOT_RUN_REQUIRES_D1_ORIGIN')
        # 55b30aa admitted proven native H4 nonhorizontal PA A+B,
        # without changing the G1/G2 D1-only origin or granting authority.
        self.assertEqual(r['source_scope'],'H4_HORIZONTAL_AND_CONDITIONAL_NONH_PA')
        proved={k:v for k,v in r['approach_counts'].items()
                if k.endswith('|NONHORIZONTAL_PA_AB_CURRENT_PROVED')}
        self.assertEqual(proved,{
            'trendline|NONHORIZONTAL_PA_AB_CURRENT_PROVED':6,
            'channel|NONHORIZONTAL_PA_AB_CURRENT_PROVED':5,
            'impulse_origin|NONHORIZONTAL_PA_AB_CURRENT_PROVED':6,
        })
        self.assertEqual(r['approach_counts']['NONHORIZONTAL_PA_ROLE_OR_PROJECTION_UNPROVED'],12)
        self.assertIsNone(r['historical_publication_at'])
        self.assertIsNone(r['actual_capture_at'])
        self.assertIsNone(r['formal'])
        self.assertEqual(r['M5'],'LOCKED')
        self.assertFalse(r['whole_market_scan'])
        self.assertEqual(r['strategy_results']['PA']['count'],24)
        self.assertEqual(r['strategy_results']['PA']['at_least70'],0)

    def test_no_real_registration(self):
        with self.assertRaises(PermissionError):
            k.run_registered_current('G18',{})
    def test_reject_wrong_identity_or_gap(self):
        f=self.fixture()
        with self.assertRaises(ValueError):
            k.run_synthetic(f,fixture_id='EURJPY',captured_at='2024-12-01T00:00:00+00:00')
        f.index=f.index.where(f.index < f.index[99],f.index+pd.Timedelta(days=1))
        with self.assertRaisesRegex(ValueError,'CONTIGUOUS'):
            k.run_synthetic(f,fixture_id='SYNTHETIC_GAP',captured_at='2024-12-01T00:00:00+00:00')
if __name__=='__main__':unittest.main()
