import unittest
import pandas as pd
from test_production_g import gb_rows,toframe,mirror
from src.production.g import FrozenZone,Obstacle
from src.production.integration.gb_observation_stage_v2 import rehearse_gb_stage,observe_actual_gb_stage

def run(rows,path):
    f=toframe(rows if path=='G3' else mirror(rows));f.index=f.index.tz_localize('UTC');f['is_closed']=True
    z=FrozenZone('z',99.5 if path=='G3'else 100,100 if path=='G3'else 100.5,'resistance'if path=='G3'else'support',4,44,'D1',4.5,True)
    obs=[Obstacle('target',110,110.4,'resistance',4,'horizontal',True,40,True)]if path=='G3'else[Obstacle('target',89.6,90,'support',4,'horizontal',True,40,True)]
    return rehearse_gb_stage(f,z,obs,instrument_id='SYNTHETIC_GB',instrument='XAU/USD',timeframe='D1',tick_size=.01,
        path=path,expected_bar_ends=f.index,obstacles_complete=True)

class TestGBStage(unittest.TestCase):
    def test_same_id_only_one_stage_and_no_a(self):
        for path,early in [('G3','G5'),('G4','G6')]:
            b=run(gb_rows()[:-1],path);c=run(gb_rows(),path)
            self.assertEqual(b['current_observations'][0]['strategy'],early)
            self.assertEqual(c['current_observations'][0]['strategy'],path)
            self.assertEqual(b['canonical_event_id'],c['canonical_event_id'])
            self.assertEqual(len(b['current_observations']),1);self.assertEqual(len(c['current_observations']),1)
            self.assertFalse(b['current_observations'][0]['formal_trade_eligible'])
            self.assertIsNone(c['formal_trade_eligible']);self.assertIsNone(c['score_awarded'])
            self.assertFalse(c['actual_source_verified'])
    def test_late_c_expiry_terminal_and_no_rebirth(self):
        q=[[101.2,102.,101.1,101.5]]
        for path in ('G3','G4'):
            b=run(gb_rows()[:-1]+q*5,path)
            late=run(gb_rows()[:-1]+q*5+[gb_rows()[-1]],path)
            self.assertEqual(late['canonical_event_id'],b['canonical_event_id'])
            self.assertEqual(late['wait_retest_age'],6);self.assertEqual(late['confirmed_age'],0)
            self.assertEqual(late['current_observations'][0]['strategy'],path)
            expired=run(gb_rows()[:-1]+q*6+[gb_rows()[-1]],path)
            self.assertEqual(expired['canonical_event_id'],b['canonical_event_id'])
            self.assertEqual(expired['original_status'],'EXPIRED');self.assertEqual(expired['current_observations'],[])
            later=run(gb_rows()+[[101.5,102.2,101.1,101.8]]*7,path)
            self.assertEqual(later['canonical_event_id'],b['canonical_event_id'])
            self.assertEqual(later['original_status'],'EXPIRED');self.assertEqual(later['current_observations'],[])
    def test_actual_absence_and_invalid(self):
        r=observe_actual_gb_stage(None,{}, {},latest_decision_at='2020-01-01T00:00:00Z')
        self.assertEqual(r['status'],'UNKNOWN');self.assertEqual(r['current_observations'],[])
        invalid=run(gb_rows()[:-1]+[[101.,102.,98.,99.]],'G3')
        self.assertEqual(invalid['original_status'],'INVALID');self.assertEqual(invalid['current_observations'],[])
