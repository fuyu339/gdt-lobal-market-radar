import unittest
import pandas as pd
import numpy as np
from src.research_simplified.hybrid_g3456_kernel import run_synthetic,run_registered_current

def fixture():
    i=np.arange(64)
    c=50+i*.015+np.sin(i/4)*1.8
    o=c+np.cos(i/2)*.05
    return pd.DataFrame({'open':o,'close':c,'high':np.maximum(o,c)+.2,'low':np.minimum(o,c)-.2,'is_closed':True},index=pd.date_range('2024-03-01',periods=64,freq='4h',tz='UTC'))

class TestG3456(unittest.TestCase):
    def test_new_synthetic_unknown_precision(self):
        r=run_synthetic(fixture(),fixture_id='SYNTHETIC_G3456_H4_UNIT64',period='H4',captured_at='2024-03-15T00:00:00+00:00')
        self.assertEqual(r['lane'],'SYNTHETIC_ONLY')
        self.assertEqual(r['precision'],'UNKNOWN')
        self.assertEqual(r['cache']['unique_prefixes'],31)
        self.assertGreater(r['counts']['A_ROOT_ROW_OBSERVATIONS'],0)
        self.assertEqual(r['current_model_phase_count'],0)
        self.assertTrue(all(v['status']=='NOT_RUN_B_C_D_PRECISION_UNKNOWN' for v in r['scores'].values()))
        self.assertEqual([v['threshold'] for v in r['scores'].values()],[70,70,60,60])
    def test_new_d1_synthetic_conditional_tick(self):
        i=np.arange(72)
        c=70+i*.03+np.cos(i/3)*2
        o=c+np.sin(i/2)*.07
        f=pd.DataFrame({'open':o,'close':c,'high':np.maximum(o,c)+.3,'low':np.minimum(o,c)-.3,'is_closed':True},index=pd.date_range('2024-01-01',periods=72,tz='UTC'))
        r=run_synthetic(f,fixture_id='SYNTHETIC_G3456_D1_UNIT72',period='D1',captured_at='2024-04-01T00:00:00+00:00',assumed_tick=.01)
        self.assertEqual(r['precision'],'SYNTHETIC_ASSUMED_NOT_BROKER')
        self.assertEqual(r['actual_age'],None)
        self.assertEqual(r['reference_RR'],None)
        # This fixed wave need not establish a valid A or B; do not modify it.
        self.assertGreater(r['counts']['A_ROOT_ROW_OBSERVATIONS'],0)
        self.assertTrue(all(v['status']=='MODELED_CURRENT_ONLY' for v in r['scores'].values()))
        self.assertEqual(r['current_model_phase_count'],sum(v['count'] for v in r['scores'].values()))
        self.assertEqual(r['cache']['unique_prefixes'],31)
    def test_bad_owner_and_identity(self):
        with self.assertRaises(PermissionError):run_registered_current('G18',{})
        with self.assertRaises(ValueError):
            run_synthetic(fixture(),fixture_id='EURJPY',period='H4',captured_at='2024-03-15T00:00:00+00:00')
if __name__=='__main__':unittest.main()
