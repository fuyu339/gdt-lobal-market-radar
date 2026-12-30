"""Original G-B technical prefix/canonical state parity; synthetic only."""
import unittest
from test_production_g import gb_rows,toframe,mirror
from src.production.g import FrozenZone,Obstacle
from src.production.integration.gb_lifecycle_bridge import bridge

def run(rows,path='G3',**kwargs):
    f=toframe(rows if path=='G3'else mirror(rows));f.index=f.index.tz_localize('UTC');f['is_closed']=True
    z=FrozenZone('z',99.5 if path=='G3'else 100,100 if path=='G3'else 100.5,'resistance'if path=='G3'else'support',4,44,'D1',4.5,True)
    obs=[Obstacle('target',110,110.4,'resistance',4,'horizontal',True,40,True)]if path=='G3'else[Obstacle('target',89.6,90,'support',4,'horizontal',True,40,True)]
    return bridge(f,z,obs,instrument_id='SYNTHETIC_GB',instrument='XAU/USD',timeframe='D1',tick_size=.01,path=path,expected_bar_ends=f.index,obstacles_complete=True,**kwargs)
class GBLifecycleTest(unittest.TestCase):
    def test_b_and_c_separate_clocks_and_no_execution(self):
        for path in ('G3','G4'):
            early=run(gb_rows()[:-1],path);full=run(gb_rows(),path)
            self.assertEqual(early['canonical_birth'],full['canonical_birth'])
            self.assertEqual(early['status'],'TECHNICAL_CANONICAL_PARITY_ONLY')
            self.assertEqual(full['first_retest_index'],46);self.assertEqual(full['canonical_current']['status'],'CONFIRMED')
            self.assertEqual(full['canonical_birth']['frozen']['entry'],None)
            self.assertIsNone(full['formal_trade_eligible']);self.assertFalse(full['formal_exhaustive'])
    def test_wait_expiry_and_dual_clock_mismatch_never_promoted(self):
        quiet=[[101.2,102.,101.1,101.5]]
        wait=run(gb_rows()[:-1]+quiet*6);self.assertEqual(wait['original_status'],'EXPIRED');self.assertTrue(wait['canonical_parity'])
        late=run(gb_rows()[:-1]+quiet*5+[gb_rows()[-1],[101.5,102.1,101.2,101.8]])
        self.assertEqual(late['first_retest_index'],51);self.assertEqual(late['original_status'],'WAIT_ENTRY');self.assertEqual(late['canonical_current']['status'],'EXPIRED');self.assertFalse(late['canonical_parity'])
        sixth=run(gb_rows()+[[101.5,102.2,101.1,101.8]]*6)
        self.assertEqual(sixth['original_status'],'EXPIRED');self.assertFalse(sixth['canonical_parity']) # original C+6 vs canonical B+6
    def test_no_formal_early_path_and_missing_calendar(self):
        f=toframe(gb_rows());f.index=f.index.tz_localize('UTC');f['is_closed']=True
        z=FrozenZone('z',99.5,100,'resistance',4,44,'D1',4.5,True)
        kw=dict(instrument_id='SYNTHETIC_GB',instrument='XAU/USD',timeframe='D1',tick_size=.01,expected_bar_ends=f.index[:-1])
        self.assertEqual(bridge(f,z,path='G5',**kw)['reason'],'NO_FORMAL_G5_G6_OR_OTHER_GB_PATH')
        self.assertEqual(bridge(f,z,path='G3',**kw)['reason'],'COMPLETE_EXPECTED_BAR_CALENDAR_UNPROVED')
if __name__=='__main__':unittest.main()
