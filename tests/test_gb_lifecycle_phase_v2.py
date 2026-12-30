import unittest
from test_production_g import gb_rows,toframe,mirror
from src.production.g import FrozenZone,Obstacle
from src.production.integration.gb_lifecycle_phase_v2 import replay_phase_v2
def run(rows,path='G3'):
    f=toframe(rows if path=='G3'else mirror(rows));f.index=f.index.tz_localize('UTC');f['is_closed']=True
    z=FrozenZone('z',99.5 if path=='G3'else 100,100 if path=='G3'else 100.5,'resistance'if path=='G3'else'support',4,44,'D1',4.5,True)
    obs=[Obstacle('target',110,110.4,'resistance',4,'horizontal',True,40,True)]if path=='G3'else[Obstacle('target',89.6,90,'support',4,'horizontal',True,40,True)]
    return replay_phase_v2(f,z,obs,instrument_id='SYNTHETIC_GB',instrument='XAU/USD',timeframe='D1',tick_size=.01,path=path,expected_bar_ends=f.index,obstacles_complete=True)
class GBPhaseV2Tests(unittest.TestCase):
    def test_normal_and_late_c_sixth_processed_not_seventh(self):
        quiet=[[101.2,102.,101.1,101.5]]
        later=[[101.5,102.2,101.1,101.8]]*7
        for path in ('G3','G4'):
            for rows,c in ((gb_rows()+later,46),(gb_rows()[:-1]+quiet*5+[gb_rows()[-1]]+later,51)):
                r=run(rows,path);self.assertTrue(r['phase_clock_verified']);self.assertEqual(r['confirmation_index'],c)
                self.assertEqual(r['confirmed_age'],6);self.assertEqual(r['last_processed_index'],c+6);self.assertEqual(r['status'],'EXPIRED')
                self.assertEqual(r['wait_retest_age'],c-45);self.assertIsNone(r['entry']);self.assertIsNone(r['formal_trade_eligible'])
    def test_wait_expiry_and_same_bar_ambiguity(self):
        wait=run(gb_rows()[:-1]+[[101.2,102.,101.1,101.5]]*7);self.assertEqual(wait['status'],'EXPIRED');self.assertEqual(wait['last_processed_index'],51);self.assertIsNone(wait['confirmation_index'])
        ambiguous=run(gb_rows()+[[101.4,112.,98.,101.5],[101.5,102.,101.1,101.8]])
        self.assertEqual(ambiguous['status'],'PATH_UNKNOWN');self.assertEqual(ambiguous['last_processed_index'],47);self.assertIsNone(ambiguous['actual_fill'])
if __name__=='__main__':unittest.main()
