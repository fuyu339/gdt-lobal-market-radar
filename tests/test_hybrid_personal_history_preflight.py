import unittest,json
from datetime import datetime,timezone
from src.collectors import hybrid_personal_history_preflight as p
NOW=datetime(2026,12,31,12,0,tzinfo=timezone.utc)
class HistoryPreflight(unittest.TestCase):
    def fixture(self, scopes=None):
        provider=b'SYNTHETIC provider evidence'; retention=b'SYNTHETIC retention evidence'
        scopes=scopes or {'G18':{'symbol':'EUR/JPY','periods':{x:{'first':'2017-01-01 00:00:00' if x=='H4' else '2017-01-01','last':'2026-12-30 00:00:00' if x=='H4' else '2026-12-30','native_calendar_sha256':'a'*64,'max_rows_per_request':1000} for x in p.PERIODS}}}
        g={'schema':p.SCHEMA,'provider':p.PROVIDER,'account_plan':'basic','account_salt':'1'*64,'account_binding':'2'*64,'valid_from_utc':'2026-12-30T00:00:00+00:00','valid_until_utc':'2027-01-02T00:00:00+00:00','provider_evidence_sha256':p.digest(provider),'retention_evidence_sha256':p.digest(retention),'private_only':True,'scopes':scopes}
        review={**g,'schema':'GDT_PRIVATE_HISTORY_RANGE_REVIEW_V1','decision':'APPROVED_PRIVATE_HISTORY_EXACT_RANGE'}; raw=json.dumps(review).encode();g['review_sha256']=p.digest(raw)
        return json.dumps(g).encode(),provider,retention,raw
    def runplan(self, fixture=None, **kw):
        opts=dict(attempts=[],now=NOW,local_rolling_reserved=0,provider_daily_used=0,reserve_credits=30,remaining_seconds=3600,provider_usage_observed_at=NOW.isoformat());opts.update(kw)
        return p.plan(*(fixture or self.fixture()),**opts)
    def test_all_periods_bounded_no_replay(self):
        attempts=[{'asset':'G18','period':'D1','lower_label':'2020-01-01','upper_label':'2022-12-31','status':'ATTEMPTED_UNKNOWN'}]
        r=self.runplan(attempts=attempts);self.assertEqual(set(x['period'] for x in r['pages']),set(p.PERIODS));self.assertEqual(r['market_API_calls'],0);self.assertTrue(all(not x['executable'] for x in r['pages']));self.assertTrue(all(x['upper_label']<'2020-01-01' or x['lower_label']>'2022-12-31' for x in r['pages'] if x['period']=='D1'))
    def test_quota_and_time(self):
        r=self.runplan(provider_daily_used=650);self.assertEqual(r['pages'],[]);self.assertGreater(r['deferred_pages'],0)
        r=self.runplan(remaining_seconds=60);self.assertEqual(r['pages'],[])
    def test_wrong_review(self):
        a,b,c,d=self.fixture();self.assertRaises(ValueError,self.runplan,(a,b,c,d+b' '))
    def test_locked_and_expiry(self):
        self.assertRaises(ValueError,self.runplan,self.fixture({'G30':{'symbol':'EUR/JPY','periods':{}}}));self.assertRaises(ValueError,self.runplan,now=datetime(2027,1,3,tzinfo=timezone.utc))
    def test_no_inferred_scope(self):
        r=self.runplan(self.fixture({'G18':{'symbol':'EUR/JPY','periods':{'D1':{'first':'2026-11-01','last':'2026-12-30','native_calendar_sha256':'a'*64,'max_rows_per_request':1000}}}}));self.assertEqual([x['period'] for x in r['pages']],['D1'])
    def test_reviewed_page_limit_and_meter_epoch(self):
        scope={'G18':{'symbol':'EUR/JPY','periods':{'D1':{'first':'2017-01-01','last':'2026-12-30','native_calendar_sha256':'a'*64,'max_rows_per_request':5000}}}}
        r=self.runplan(self.fixture(scope));self.assertEqual(len(r['pages']),1);self.assertEqual(r['pages'][0]['reviewed_max_rows_per_request'],5000)
        scope['G18']['periods']['D1']['max_rows_per_request']=5001
        self.assertRaises(ValueError,self.runplan,self.fixture(scope))
        self.assertRaises(ValueError,self.runplan,provider_usage_observed_at='2026-12-30T23:59:59+00:00')
