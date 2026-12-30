import unittest
from types import SimpleNamespace
from datetime import datetime,timedelta,timezone
from test_production_pa import run as pa_run
from test_production_g import gr_rows,gb_rows,mirror,toframe
from test_production_decisions import asset,plan
from src.production.g import FrozenZone,Obstacle,replay_g
from src.production.lifecycle import make_event,advance_event
from src.production.decisions import assess_plan
from src.production.integration.old_signal_a_exclusion_v2 import _bound,prove_old_signal_not_current_A

class TestOldSignalExclusion(unittest.TestCase):
    def test_original_pa_and_g_old_signals_not_current(self):
        pa=pa_run(append_rows=[(100.5,100.7,100.3,100.6)]*32)
        self.assertEqual(pa.PA_Signal,'TRUE')
        self.assertTrue(all(p.status!='CURRENT' and p.eligible!='TRUE' for p in pa.paths))
        self.assertEqual(_bound(SimpleNamespace(method='PA'),32),32)
        for g in ('G1','G2','G3','G4'):
            short=g in ('G2','G4');rev=g in ('G1','G2')
            rows=(gr_rows() if rev else gb_rows())+[[102.6,103.,102.4,102.8]]*32
            f=toframe(mirror(rows) if short else rows)
            z=FrozenZone('s',100 if short else 99.5,100.5 if short else 100,
                ('resistance' if short else 'support') if rev else ('support' if short else 'resistance'),4,44,'D1',4.5,True)
            obs=[Obstacle('t',89.6,90,'support',4,'horizontal',True,40,True)] if short else [Obstacle('t',110,110.4,'resistance',4,'horizontal',True,40,True)]
            e=replay_g(f,z,obs,instrument='XAU/USD',timeframe='D1',tick_size=.01,history_complete=True,obstacles_complete=True)[g]
            self.assertEqual(e.signal_idx,45);self.assertIsNotNone(e.confirmation_idx)
            self.assertIn(e.status,('EXPIRED','INVALID'));self.assertIsNot(e.eligible,True)
            minimum=_bound(SimpleNamespace(method='G',rule=g),32)
            self.assertGreaterEqual(len(f)-1-e.confirmation_idx,minimum)
            self.assertIs(assess_plan(asset(),plan('G',confirmed_age_bars=minimum))['eligible'],False)
        self.assertIsNone(prove_old_signal_not_current_A(None)['current_original_A_eligible'])
    def test_old_generic_unknown_flags_cannot_be_used_as_original_signal_proof(self):
        # Counterexample to arbitrary canonical age or caller flag authority.
        # This is NOT a legitimate original G strategy confirmation.
        t=datetime(2020,1,1,tzinfo=timezone.utc)
        e=make_event(instrument='SYNTHETIC',timeframe='D1',zone_id='z',strategy='G3',direction='long',
              signal_time=t.isoformat(),frozen={'entry':None,'stop':99,'target':101,'entry_style':'post_confirmation_quote'},
              ttl=6,status='UNKNOWN')
        for i in range(1,32):
            e=advance_event(e,[{'bar_end':(t+timedelta(days=i)).isoformat(),'is_closed':True,'open':100,'high':100.2,'low':99.8,'close':100}])
        self.assertEqual(e['status'],'UNKNOWN')
        e=advance_event(e,[{'bar_end':(t+timedelta(days=32)).isoformat(),'is_closed':True,'open':100,'high':100.2,'low':99.8,
            'close':100,'strategy_confirmation_verified':True}])
        self.assertEqual(e['status'],'CONFIRMED')
        e=advance_event(e,[{'bar_end':(t+timedelta(days=33)).isoformat(),'is_closed':True,'open':100,'high':100.2,'low':99.8,
            'close':100,'entry_touch':True,'verified_entry_path':True,'quote_verified':True}])
        self.assertEqual(e['status'],'ELIGIBLE');self.assertIsNone(e['actual_fill'])
