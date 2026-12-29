"""Synthetic owner path regression; no actual provider or receipt."""
import json
import unittest
from datetime import datetime, timezone, timedelta
from math import sin,cos
from src.collectors import hybrid_twelve_owner as owner,hybrid_twelve_current as intake
from src.research_simplified import hybrid_owner_scan as scan
from test_hybrid_owner_scan import TestOwnedScan as _Fixture

class TestOptInOwnerContext(unittest.TestCase):
    def test_bound_h4_reads_same_owner_daily_stale_not_score(self):
        fixture=_Fixture()
        fixture.setUp()
        try:
            now=datetime(2026,12,26,10,tzinfo=timezone.utc)
            # Sydney daylight time UTC+11, local phase3 is UTC phase0.
            first=datetime(2026,11,1,tzinfo=timezone.utc)
            rows=[]
            for i in range(250):
                c=80+sin(i/7)*2+i*.012;o=c+cos(i/5)*.09
                label=(first+timedelta(hours=4*i)).strftime(intake.H4_FMT)
                rows.append(dict(datetime=label,open=f'{o:.5f}',close=f'{c:.5f}',
                                 high=f'{max(c,o)+.2:.5f}',low=f'{min(c,o)-.2:.5f}'))
            p=intake.plan('G18','H4',rows[0]['datetime'],rows[-1]['datetime'],now=now)
            raw=json.dumps({'status':'ok','meta':{'symbol':'EUR/JPY','interval':'4h'},'values':rows}).encode()
            h='a'*64
            owner._run_capture(p,fixture.backend,'mac',fixture.dbroot,
                               {'rights_receipt_sha256':h,'canonical_owner_receipt_sha256':h},
                               lambda *_:(raw,now),lambda:'synthetic-no-real-key',clock=lambda:now,synthetic=True)
            result=scan._run(fixture.dbroot,'G18','H4',synthetic=True,include_multiperiod_context=True)
            ctx=result['multiperiod_context']
            self.assertEqual(ctx['status'],'CURRENT_BACKGROUND_ONLY')
            self.assertTrue(ctx['daily_missing_expected'])
            self.assertFalse(ctx['score_transport_allowed'])
            self.assertIsNone(ctx['evidence']['D1']['direction'])
            self.assertEqual(result['branch_errors'],{})
            self.assertFalse(result['actual_market'])
        finally:
            fixture.tearDown()

if __name__=='__main__':unittest.main()
