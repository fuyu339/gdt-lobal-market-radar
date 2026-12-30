"""Original G-R three-close waiting window; no simulated execution."""
import unittest
from copy import deepcopy
import pandas as pd
from tests.test_historical_lifecycle_v2_gr import case
from src.production.integration.historical_lifecycle_v2 import rehearse_g_reversal

def extend(path,third_confirm=True):
    s,b,z,obs=case(path)
    first=[100.2,100.8,100.1,100.4]
    confirm=[100.8,103.2,100.3,102.5]
    def mirrored(row):
        o,h,l,c=row;return [200-o,200-l,200-h,200-c] if path=='G2' else row
    r=b.iloc[:46].copy()
    later=pd.DataFrame([mirrored(first),mirrored(first),mirrored(confirm if third_confirm else first)],
          columns=['open','high','low','close'],index=pd.date_range(r.index[-1]+pd.Timedelta(days=1),periods=3,tz='UTC'))
    later['is_closed']=1
    return s,pd.concat([r,later]),z,obs

class TestGRWindow(unittest.TestCase):
    def test_third_bar_confirmation_precedes_expiry_zero_confirmed_age(self):
        for path in ('G1','G2'):
            s,b,z,obs=extend(path)
            out=rehearse_g_reversal(s,b,z,obs,symbol='XAU/USD',tick_size=.01,confirmation_wait=True)
            self.assertEqual(out['status'],'TECHNICAL_CONFIRMATION_WAIT_REPLAYED',out)
            self.assertEqual([x['event']['status'] for x in out['transition_receipts']],['WAIT_CONFIRM','WAIT_CONFIRM','CONFIRMED'])
            self.assertEqual(out['event']['age'],3);self.assertEqual(out['event']['confirmed_age'],0)
            self.assertIsNone(out['formal_trade_eligible']);self.assertIsNone(out['event']['frozen']['entry'])
            self.assertFalse(out['live_inventory_ready'])
        print('GR_THIRD_CLOSE_CONFIRMATION_PRECEDES_TIMEOUT_NO_CONFIRMED_AGE')

    def test_three_bar_timeout_and_after_confirmation_not_advanced(self):
        s,b,z,obs=extend('G1',False)
        out=rehearse_g_reversal(s,b,z,obs,symbol='XAU/USD',tick_size=.01,confirmation_wait=True)
        self.assertEqual(out['status'],'TECHNICAL_CONFIRMATION_WAIT_REPLAYED',out)
        self.assertEqual(out['event']['status'],'EXPIRED');self.assertEqual(out['event']['confirmed_age'],0)
        _,b,z,obs=extend('G1')
        b.iloc[46,b.columns.get_indexer(['open','high','low','close'])]=[100.8,103.2,100.3,102.5]
        out=rehearse_g_reversal(s,b,z,obs,symbol='XAU/USD',tick_size=.01,confirmation_wait=True)
        self.assertEqual(len(out['transition_receipts']),1);self.assertEqual(out['unprocessed_closed_bars'],2)
        self.assertEqual(out['event']['confirmed_age'],0)
        print('GR_TIMEOUT_AND_POST_CONFIRMATION_NO_QUOTE_TRACKING')
