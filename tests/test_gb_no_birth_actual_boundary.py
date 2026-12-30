import unittest
from unittest.mock import patch
from test_gb_actual_phase_v2 import ActualGBTests,P
from src.production.integration.gb_actual_phase_v2 import project_actual_gb

def fixture(negative=True):
    slot,f,c,s,o,_=ActualGBTests().setup_case()
    i=slot.signal_idx
    f={k:v.iloc[:i+1].copy() for k,v in f.items()}
    if negative:
        for frame in f.values():frame.loc[frame.index[-1],['open','high','low','close']]=[99.8,100.1,99.7,99.9]
    c=dict(list(c.items())[:2]);s=s[:2]
    return slot,f,c,s,o,f['D1'].index[-1]

class NoBirthBoundary(unittest.TestCase):
    def test_original_watch_only_exact_root(self):
        # Mock the independent authority boundary, not the original kernel.
        slot,f,c,s,o,latest=fixture()
        with patch(P+'verify_actual_clock',side_effect=s),patch(P+'_rows',return_value=o),patch(P+'_source_tick',return_value=({'symbol':'XAU/USD'},.01)):
            r=project_actual_gb(slot,f,c,latest_decision_at=latest)
        self.assertEqual(r['status'],'NO_BIRTH_TECHNICALLY_VERIFIED',r)
        self.assertTrue(r['technical_no_birth']);self.assertIsNone(r['formal_trade_eligible'])
        self.assertFalse(r['formal_slot_exhaustive'])
        slot,f,c,s,o,latest=fixture(False)
        with patch(P+'verify_actual_clock',side_effect=s),patch(P+'_rows',return_value=o),patch(P+'_source_tick',return_value=({'symbol':'XAU/USD'},.01)):
            r=project_actual_gb(slot,f,c,latest_decision_at=latest)
        self.assertEqual(r['status'],'ACTUAL_TECHNICAL_PHASE',r);self.assertIsNone(r.get('technical_no_birth'))
    def test_missing_clock_old_zone_or_tick_never_negative(self):
        slot,f,c,s,o,latest=fixture()
        with patch(P+'verify_actual_clock',return_value=None):
            r=project_actual_gb(slot,f,c,latest_decision_at=latest)
        self.assertEqual(r['status'],'UNKNOWN')
        s[0].universe.members[0].active=False
        with patch(P+'verify_actual_clock',side_effect=s):
            r=project_actual_gb(slot,f,c,latest_decision_at=latest)
        self.assertEqual(r['status'],'UNKNOWN')
        slot,f,c,s,o,latest=fixture()
        with patch(P+'verify_actual_clock',side_effect=s),patch(P+'_rows',return_value=o),patch(P+'_source_tick',return_value=({'symbol':'XAU/USD'},None)):
            r=project_actual_gb(slot,f,c,latest_decision_at=latest)
        self.assertEqual(r['status'],'UNKNOWN')
