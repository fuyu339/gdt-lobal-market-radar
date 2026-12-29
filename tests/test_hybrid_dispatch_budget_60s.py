"""Sixty-second reservation maximum, actual dispatch-time conservative budget."""
import unittest
from datetime import datetime,timedelta,timezone
from src.research_simplified import hybrid_coordination as c
NOW=datetime(2026,12,26,12,tzinfo=timezone.utc)
def state(entries):
    s=c.initialize(owner='cloud',at=NOW.isoformat(),rolling_attempts=entries,
        independently_verified_ledger_sha='a'*64,public_head=None,independently_verified_public_head_sha='b'*64)
    s=c.begin(s,actor='cloud',run_id='synthetic-60',at=NOW.isoformat())
    return c.reserve(s,actor='cloud',run_id='synthetic-60',credits=1,at=NOW.isoformat())
def attempt(seconds,credits):return {'at':(NOW-timedelta(seconds=seconds)).isoformat(),'credits':credits}
def fresh(s,age):return c.reservation_fresh(s,actor='cloud',run_id='synthetic-60',evaluated_at=(NOW+timedelta(seconds=age)).isoformat())
class DispatchBudget(unittest.TestCase):
    def test_exact_age_and_immutable_debit(self):
        s=state([]);self.assertTrue(fresh(s,60));self.assertFalse(fresh(s,60.000001));self.assertFalse(fresh(s,-.000001))
        self.assertEqual(s['attempts'][-1]['at'],NOW.isoformat())
    def test_delayed_predecessors_cannot_bunch(self):
        # Seven debits just outside the reserve-minute window might
        # have reached provider during the next minute; current debit is 8th.
        s=state([attempt(61,7)])
        self.assertFalse(fresh(s,0));self.assertTrue(fresh(s,60))
    def test_rolling_day_margin_and_unknown(self):
        # Account history may omit up to one minute of delayed dispatches.
        self.assertFalse(fresh(state([attempt(7200,783)]),1))
        self.assertTrue(fresh(state([attempt(7200,782)]),1))
        s=state([]);s['owner']='mac';self.assertFalse(fresh(s,1))
