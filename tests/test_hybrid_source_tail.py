from datetime import datetime,timedelta,timezone
import unittest
from src.research_simplified.hybrid_source_tail import expected_label,diagnose,completion_floor
from src.collectors import hybrid_twelve_current as intake,hybrid_personal_collector as collector

class PrivateSourceTail(unittest.TestCase):
    def test_documented_nominal_vs_request_guard_and_h4_latest_plan(self):
        # Sydney date rolls at 13:00 UTC during summer. Retain stricter UTC
        # D1 guard; do not request a same-UTC-date row solely by inference.
        at=datetime.fromisoformat('2026-12-30T13:03:00+00:00')
        self.assertEqual(expected_label('D1',at),'2026-12-30')
        self.assertEqual(expected_label('D1',at,requestable=True),'2026-12-29')
        for case,wanted in [('2026-12-30T04:03:00+00:00','2026-12-30 00:00:00'),
                            ('2026-09-30T05:03:00+00:00','2026-09-30 01:00:00'),
                            ('2026-10-04T05:03:00+00:00','2026-10-04 00:00:00')]:
            stamp=datetime.fromisoformat(case)
            label=expected_label('H4',stamp)
            self.assertEqual(label,wanted)
            p=next(x for x in collector.plans(('G18',),stamp) if x['period']=='H4')
            self.assertEqual(p['request']['end_date'],label)
            self.assertLessEqual(completion_floor('H4',label),stamp-timedelta(minutes=2))
            self.assertEqual(intake._label('H4',label).astimezone(intake.SYDNEY).hour%4,3)
        # UTC midnight guard boundary: avoid constructing an invalid D1 plan.
        midnight=datetime.fromisoformat('2026-12-30T00:01:00+00:00')
        self.assertEqual(expected_label('D1',midnight,requestable=True),'2026-12-28')
    def test_bound_nominal_receipt_vs_missing_invalid_or_stale(self):
        # Holiday remains in documented composite calendar.
        now=datetime.fromisoformat('2026-12-26T06:00:00+00:00')
        for period in ('D1','H4'):
            label=expected_label(period,now)
            prior=(intake._label(period,label)-timedelta(days=1) if period=='D1' else intake._label(period,label)-timedelta(hours=4))
            earlier=prior.date().isoformat() if period=='D1' else prior.strftime(intake.H4_FMT)
            page={'lower':earlier,'upper':label,'captured_at':now,'accepted_labels':{earlier,label}}
            def check(a,b,p):return diagnose(period,valid_labels=a,invalid_labels=b,admitted_pages=p,as_of=now)
            d=check([earlier,label],[],[page]);self.assertTrue(d['source_nominal_latest_verified']);self.assertFalse(d['latest_market_verified'])
            self.assertEqual(check([earlier],[],[dict(page,accepted_labels={earlier})])['nominal_status'],'REQUESTED_NOMINAL_LABEL_NOT_RETURNED')
            self.assertEqual(check([earlier],[label],[page])['nominal_status'],'NOMINAL_LABEL_INVALID_OHLC')
            self.assertEqual(check([earlier],[],[dict(page,upper=earlier)])['nominal_status'],'CAPTURE_REQUEST_CUTOFF_BEHIND')
            self.assertFalse(check([earlier,label],[],[dict(page,captured_at=completion_floor(period,label))])['source_nominal_latest_verified'])
            # An unrelated later capture cannot witness this label.
            self.assertFalse(check([earlier,label],[],[dict(page,accepted_labels={earlier})])['source_nominal_latest_verified'])
