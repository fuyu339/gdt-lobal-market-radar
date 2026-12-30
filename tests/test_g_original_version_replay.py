"""Fixed original version replay through frozen G kernel; all fixtures synthetic."""
from dataclasses import replace
import unittest
from unittest.mock import patch
import pandas as pd
from tests.test_production_g import gr_rows,gb_rows,mirror
from src.production.g import FrozenZone,Obstacle
from src.production.structure.formal_obstacle_v2 import PERIODS
from src.production.integration.historical_inventory import CandidateSlot,_digest,_iso
from src.production.integration import g_original_version_replay as m

def fixture(path,freeze=40,early=False):
    short=path in ('G2','G4');reverse=path in ('G1','G2')
    rows=gr_rows()[:46] if reverse else gb_rows()[:46]
    if not reverse and not early:
        rows[freeze+1:45]=[[99.8,101.8,97.8,99.8]for _ in rows[freeze+1:45]]
    if reverse and freeze<40:rows[freeze+1:42]=[[102,104,101,102]for _ in rows[freeze+1:42]]
    if reverse and early:rows[freeze+1]=[99.6,101.3,99.4,100.5]
    if short:rows=mirror(rows)
    b=pd.DataFrame(rows,columns=['open','high','low','close'],index=pd.date_range('2026-01-01',periods=len(rows),tz='UTC'));b['is_closed']=True;b['bar_start']=b.index-pd.Timedelta(days=1)
    z=FrozenZone('z',100 if short else 99.5,100.5 if short else 100,'support' if path in ('G1','G4')else 'resistance',3,freeze,'D1',4.5,True,1)
    obs=[Obstacle('first',89.6 if short else 110,90 if short else 110.4,'support' if short else 'resistance',4,'horizontal',True,40,True)]
    direction='short'if short else 'long';cut=_iso(b.index[45]);prior=_iso(b.index[44]);payload=['G','G11','fixture','D1',cut,'rules-fixture',direction,path,prior,'z',1]
    slot=CandidateSlot(_digest(payload),'G','G11','fixture','D1',cut,'rules-fixture',direction,path,45,45,prior,'prior','signal',{}, {},'z',1,'prior-zone')
    return slot,b,z,tuple(obs)

def run(path,freeze=40,early=False):
    s,b,z,o=fixture(path,freeze,early);return m.rehearse_fixed_original_version(s,b,z,o,symbol='XAU/USD',tick=.01)

class FixedOriginalReplayTest(unittest.TestCase):
    def test_all_original_current_first_triggers_after_older_freeze(self):
        for path in ('G1','G2','G3','G4'):
            r=run(path);self.assertEqual(r['status'],'CURRENT_FIRST_TRIGGER_VERIFIED',r);self.assertEqual(r['initial_frozen_index'],40);self.assertEqual(r['event'].signal_idx,45)
            self.assertFalse(r['actual_source_verified']);self.assertIsNone(r['formal_trade_eligible']);self.assertFalse(r['formal_exhaustive'])
    def test_old_touch_and_breakout_never_refreeze(self):
        for path in ('G1','G2','G3','G4'):
            r=run(path,early=True);self.assertEqual(r['status'],'UNKNOWN',r);self.assertEqual(r['reason'],'ORIGINAL_G_EARLIER_TRIGGER_EVENT_HISTORY_REQUIRED');self.assertEqual(r['prior_trigger_index'],41);self.assertTrue(r['earlier_runtime_event_id']);self.assertIsNone(r['event'])
    def test_expired_gr_never_revived_and_current_no_breakout_is_negative(self):
        for path in ('G1','G2'):
            r=run(path,freeze=32);self.assertEqual(r['status'],'NO_BIRTH_TECHNICALLY_VERIFIED',r);self.assertEqual(r['reason'],'ORIGINAL_G_REVERSAL_ALREADY_EXPIRED_WITHOUT_TOUCH')
        s,b,z,o=fixture('G3');b.iloc[45,b.columns.get_indexer(['open','high','low','close'])]=[99.8,101.8,97.8,99.8]
        r=m.rehearse_fixed_original_version(s,b,z,o,symbol='XAU/USD',tick=.01);self.assertEqual(r['status'],'NO_BIRTH_TECHNICALLY_VERIFIED',r);self.assertIsNone(r['formal_trade_eligible'])
    def test_missing_old_actual_clock_and_wrong_version_rejected_before_source(self):
        s,b,z,o=fixture('G1');f={k:b for k in PERIODS}
        with patch.object(m,'verify_actual_clock')as clock:
            r=m.verify_fixed_original_version_replay(s,f,{},initial_as_of=b.index[40],latest_decision_at=b.index[45])
            self.assertEqual(r['reason'],'ORIGINAL_G_EACH_CLOSED_ROLE_REVIEW_REQUIRED');clock.assert_not_called();self.assertFalse(r['actual_source_verified'])
        self.assertEqual(m.rehearse_fixed_original_version(s,b,replace(z,version=2),o,symbol='XAU/USD',tick=.01)['status'],'UNKNOWN')
