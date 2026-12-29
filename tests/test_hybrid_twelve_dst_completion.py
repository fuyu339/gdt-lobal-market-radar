"""Source-clock completion bounds only; deterministic synthetic responses."""
import json
from hashlib import sha256
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from src.collectors import hybrid_twelve_current as intake

UTC=timezone.utc

class TwelveDSTCompletionTests(TestCase):
    def test_completion_bound_without_relabelling_or_calendar_authority(self):
        # These are Sydney nominal phase-3 intervals, not proven provider
        # session boundaries. Never admit before either plausible endpoint.
        cases=[('2027-04-03 12:00:00',5), # civil rollback, nominal closes later
               ('2026-10-03 13:00:00',4), # civil advance, elapsed closes later
               ('2026-12-26 12:00:00',4)] # ordinary slots overlap exactly
        for label,hours in cases:
            with self.subTest(label=label):
                start=intake._label('H4',label);bound=start+timedelta(hours=hours)
                # Capture planning keeps its original 2-minute safety delay.
                with self.assertRaises(ValueError):
                    intake.plan('G18','H4',label,label,now=bound+timedelta(minutes=1))
                accepted_plan=intake.plan('G18','H4',label,label,now=bound+timedelta(minutes=2))
                self.assertEqual(accepted_plan['request']['start_date'],label)
                self.assertEqual(accepted_plan['request']['end_date'],label)
                body={'status':'ok','meta':{'symbol':'EUR/JPY','interval':'4h','timezone':'UTC'},
                      'values':[{'datetime':label,'open':'1.0','high':'1.1','low':'0.9','close':'1.0'}]}
                receipt,rows,invalid=intake.validate_response(json.dumps(body).encode(),accepted_plan,bound+timedelta(minutes=3))
                self.assertEqual(rows,[(label,'1.0','1.1','0.9','1.0')]);self.assertEqual(invalid,[])
                self.assertEqual(receipt['first_market_label'],label)
                self.assertEqual(receipt['last_market_label'],label)
                self.assertEqual(receipt['M5'],'LOCKED');self.assertFalse(receipt['actual_network_verified'])
                self.assertIsNone(receipt['historical_publication_at']);self.assertFalse(receipt['source_owner_registered'])
                print('H4_BOUND_SYNTHETIC',label,bound.isoformat(),'LABEL_UNCHANGED',flush=True)

    def test_direct_plan_cannot_bypass_independent_transition_completion(self):
        label='2027-04-03 12:00:00';start=intake._label('H4',label)
        with self.assertRaises(ValueError):
            intake.plan('G18','H4',label,label,now=start+timedelta(hours=4,minutes=3))

    def test_resealed_old_unsafe_plan_is_rebuilt_and_rejected(self):
        label='2027-04-03 12:00:00';start=intake._label('H4',label)
        safe=intake.plan('G18','H4',label,label,now=start+timedelta(hours=5,minutes=3))
        earlier=start+timedelta(hours=4,minutes=3)
        # Mimic the formerly accepted fixed-elapsed-only plan; a self hash
        # does not establish independent completion or bypass plan rebuild.
        old={**safe,'planned_at_utc':earlier.isoformat()};old.pop('plan_sha256')
        old['plan_sha256']=sha256(json.dumps(old,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        raw=json.dumps({'status':'ok','meta':{'symbol':'EUR/JPY','interval':'4h','timezone':'UTC'},
            'values':[{'datetime':label,'open':'1.0','high':'1.1','low':'0.9','close':'1.0'}]}).encode()
        with self.assertRaisesRegex(ValueError,'PRODUCT_H4_COMPLETION_OR_PAGE_SIZE_STOP'):
            intake.validate_response(raw,old,earlier)
