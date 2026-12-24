"""Synthetic structural QA and lifecycle expiry tests; never market qualification."""
import unittest
from datetime import datetime,timedelta,timezone
from src.production.research.window_audit import audit_window
from src.production.lifecycle import make_event,advance_event

T=datetime(2025,1,1,tzinfo=timezone.utc)
def stamp(i):return (T+timedelta(hours=i)).isoformat()
def bar(i=0,**changes):
    return dict(instrument_id='SYN',timeframe='H4',source_sha256='a'*64,
        bar_start=stamp(i),bar_end=stamp(i+4),open=100,high=102,low=99,close=101,
        is_closed=1,calendar_complete='UNVERIFIED',first_observed_minute=stamp(i),
        last_observed_minute=stamp(i+3),minute_count=239,wall_clock_minutes=240,
        gap_count_gt_1min=1,**{})|changes

def audit(rows):return audit_window(rows,instrument='SYN',timeframe='H4',source_sha256='a'*64)
class WindowAuditTests(unittest.TestCase):
    def test_closed_does_not_prove_calendar(self):
        r=audit([bar(),bar(4)])
        self.assertEqual((r['structurally_closed'],r['calendar_unverified'],r['partial_wallclock']), (2,2,2))
        self.assertFalse(r['formal_eligible'])
        self.assertNotIn('close',r)
    def test_conflict_and_duplicate_not_silently_removed(self):
        r=audit([bar(),bar(),bar(close=100),bar(4)])
        self.assertEqual((r['duplicate_windows'],r['conflicting_windows'],r['reversed_or_equal_end']), (2,1,2))
    def test_minute_at_end_invalid_and_naive_rejected(self):
        r=audit([bar(last_observed_minute=stamp(4)),bar(4,bar_end='2025-01-01T08:00:00')])
        self.assertEqual((r['minute_bounds_invalid'],r['invalid_rows']), (1,1))
    def test_source_mismatch_and_wrong_wall_count(self):
        r=audit([bar(source_sha256='b'*64,wall_clock_minutes=239)])
        self.assertEqual((r['scope_conflicts'],r['minute_count_invalid']), (1,1))
    def test_final_sixth_bar_first_then_expire(self):
        e=make_event(instrument='SYN',timeframe='H4',zone_id='Z',strategy='PA',direction='long',signal_time=stamp(0),frozen=dict(entry=100,stop=90,target=120,entry_style='breakout'),ttl=3,status='ELIGIBLE')
        bars=[dict(bar_end=stamp(i*4),is_closed=True,open=101,high=102,low=100,close=101) for i in range(1,7)]
        self.assertEqual(advance_event(e,bars)['status'],'EXPIRED')
        seventh=bars+[dict(bars[-1],bar_end=stamp(28),high=120)]
        self.assertEqual(advance_event(e,seventh)['status'],'EXPIRED')
        sixth=bars[:-1]+[dict(bars[-1],high=120)]
        self.assertEqual(advance_event(e,sixth)['status'],'COMPLETED')
        self.assertIsNone(advance_event(e,sixth)['actual_fill'])
if __name__=='__main__':unittest.main()
