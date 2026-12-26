"""Pure synthetic daily merge control; no market or actual report."""
from datetime import datetime,timezone,timedelta
import unittest
from src.research_simplified import hybrid_phase_daily_aggregate as a
NOW=datetime(2024,7,20,0,0,tzinfo=timezone.utc)
ROSTER=[{'instrument_id':'SYNTHETIC_A','symbol':'SYNTHETIC_A','name':'Fixture A','pool':'global'},{'instrument_id':'SYNTHETIC_B','symbol':'SYNTHETIC_B','name':'Fixture B','pool':'etf'}]
def fixture(asset,period,score,identity,pool='global'):
    stamp=NOW-timedelta(minutes=1)
    coverage={'instrument_id':asset,'period':period,'pool':pool,'strategy_status':dict.fromkeys(a.base.METHODS,'COMPUTED'),'actual_capture_at':None,'last_market_label':'2024-07-18'}
    row={'asset':asset,'period':period,'pool':pool,'candidate_id':identity,'strategy':'PA','direction':'long','scores':{'new':{'score_lower':score,'score_upper':score,'threshold':70,'eligible':score>=70,'blocked':False}},'cross_capture_identity':'UNKNOWN_NOT_LINKED','actual_capture_at':None,'last_market_label':'2024-07-18'}
    meta={'lane':'SYNTHETIC_ONLY','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','model_definition':[a.v12.VERSION,a.v12.DEFINITION_SHA256],'report_clock_utc':stamp.isoformat(),'report_id':identity,'receipt_sha256':'a'*64,'coverage':[coverage]}
    return(meta,[row],[(asset,period)])
class Aggregate(unittest.TestCase):
    def test_synthetic_disjoint_scope_and_version_date(self):
        sources=[fixture('SYNTHETIC_A','D1',77,'a'),fixture('SYNTHETIC_B','D1',68,'b','etf'),fixture('SYNTHETIC_A','H4',79,'c')]
        def run(x):return a.aggregate_verified(x,now=NOW,synthetic=True,fixture_roster=ROSTER)
        d=run(sources);self.assertEqual(d['lane'],'SYNTHETIC_ONLY');self.assertEqual(d['scope_count'],3);self.assertEqual(d['candidate_count'],3)
        self.assertEqual(len(d['boards']['global']),1);self.assertEqual(d['boards']['global'][0]['score_lower'],79);self.assertEqual(d['API_requests'],0)
        import json
        self.assertEqual(json.loads(json.dumps(d,allow_nan=False)),d)
        self.assertEqual(d['sources'][0]['generated_at_utc'],(NOW-timedelta(minutes=1)).isoformat())
        for bad_clock in ('2024-07-20T00:00:00',None,42):
            with self.assertRaisesRegex(PermissionError,'REPORT_CLOCK'):
                run([sources[0],(sources[1][0]|{'report_clock_utc':bad_clock},*sources[1][1:])])
        with self.assertRaises(PermissionError):run([sources[0],fixture('SYNTHETIC_A','D1',78,'d')])
        bad=sources[1][0]|{'model_definition':['other','sha']}
        with self.assertRaises(PermissionError):run([sources[0],(bad,*sources[1][1:])])
        stale=sources[1][0]|{'report_clock_utc':(NOW-timedelta(days=1)).isoformat()}
        with self.assertRaises(PermissionError):run([sources[0],(stale,*sources[1][1:])])
