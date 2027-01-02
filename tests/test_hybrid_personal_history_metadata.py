import base64,hashlib,json,sqlite3,unittest
from contextlib import closing
from datetime import datetime,timezone
from unittest.mock import patch
from src.collectors import hybrid_personal_history_metadata as m,hybrid_personal_collector as collector
KEY='SYNTHETIC_FIXTURE_ONLY'

class Metadata(unittest.TestCase):
    def setUp(self):
        from tests.test_hybrid_personal_history_executor import HistoryExecutor
        f=HistoryExecutor();f.setUp();self.f=f;self.addCleanup(f.doCleanups)
        self.bad=False;self.fail=False;self.higher=False;self.usage=0
    def send(self,path,params,key):
        f=self.f;f.calls.append((path,params));self.assertEqual(key,KEY)
        # Actual restored content-addressed private checkpoint contains an
        # ATTEMPTED debit before any simulated transport, including usage.
        from src.research_simplified import hybrid_simple_backup as b
        _,manifest=b.latest(f.store,'current-product.sqlite')
        out=f.dir/f'metadata-restore-{len(f.calls)}.sqlite'
        b.reconstruct(f.store,manifest,'personal-quota.sqlite',out)
        with closing(sqlite3.connect(out)) as q:
            self.assertGreater(q.execute("SELECT count(*) FROM debits WHERE outcome='ATTEMPTED'").fetchone()[0],0)
        f.advance(1)
        if path=='/api_usage':
            obj={'status':'ok','plan_category':'basic','current_usage':0,'daily_usage':self.usage,'plan_limit':8,'plan_daily_limit':800,'timestamp':f.t.strftime('%Y-%m-%d %H:%M:%S')}
        elif path=='/symbol_search':
            obj={'status':'ok','data':[{'symbol':params['symbol'],'access':{'plan':'grow' if self.higher else 'basic'}}]}
        else:
            self.assertEqual(path,'/earliest_timestamp')
            if self.fail:raise ValueError('SYNTHETIC_TRANSPORT_UNKNOWN')
            label='2020-01-01 00:00:00' if params['interval']=='4h' else '2020-01-01'
            obj={'status':'ok','datetime':label,'unix_time':1577836800}
            if self.bad:obj['price']='123'
        return m.canonical(obj),f.t
    def runit(self,roster=None,**kwargs):
        f=self.f;opts=dict(lock_path=f.state/'production.lock',publish_intent=f.checkpoint,enabled=True,now=lambda:f.t,send=self.send,sleep=f.advance,monotonic=lambda:f.clock)
        opts.update(kwargs)
        # narrow the frozen roster in this fixture to exercise all four
        # periods without spending time reconstructing 19 synthetic scopes;
        # production roster is never changed.
        with patch.object(m,'metadata_assets',return_value=roster or {'G18':'EUR/JPY'}):
            return m.execute_after_report(f.data,lambda:KEY,**opts)
    def q(self,sql):
        with closing(sqlite3.connect(self.f.data/'personal-quota.sqlite')) as q:return q.execute(sql).fetchall()
    def test_routes_and_disabled(self):
        self.assertTrue(collector._metadata_route_allowed('/earliest_timestamp',{'symbol':'EUR/JPY','interval':'1month'}))
        self.assertTrue(collector._metadata_route_allowed('/earliest_timestamp',{'symbol':'GBP/CHF','interval':'1week'}))
        self.assertTrue(collector._metadata_route_allowed('/earliest_timestamp',{'symbol':'EUR/CAD','interval':'1week'}))
        self.assertFalse(collector._metadata_route_allowed('/earliest_timestamp',{'symbol':'EUR/JPY','interval':'4h'}))
        self.assertFalse(m.allowed('/time_series',{'symbol':'EUR/JPY','interval':'1day'}))
        self.assertEqual(len(m.pre.ASSETS),19)
        self.assertEqual(len(m.metadata_assets()),28)
        from pathlib import Path
        roster=json.loads((Path(__file__).parents[1]/'config/production_instruments.json').read_text())
        self.assertEqual(m.metadata_assets(), {a['instrument_id']:a['symbol'] for a in roster['instruments'] if a['asset_class']=='FX'})
        for symbol in m.ADDITIONAL_FX_METADATA.values():
            self.assertEqual(len(m.routes(symbol)),5)
            self.assertFalse(m.allowed('/time_series',{'symbol':symbol,'interval':'1day'}))
        self.assertFalse(m.allowed('/symbol_search',{'symbol':'XAU/USD','show_plan':'true'}))
        self.assertEqual(self.runit(enabled=False)['status'],'HISTORY_METADATA_DISABLED');self.assertFalse(self.f.calls)
    def test_four_periods_durable_checkpoint_and_no_replay(self):
        r=self.runit();self.assertEqual(r['status'],'HISTORY_METADATA_BATCH_COMPLETE',r)
        self.assertEqual(r['new_metadata'],5);self.assertEqual(r['price_requests'],0);self.assertEqual(r['actual_requests'],6)
        usage_pin=m.pre.digest(m.canonical(json.loads(self.q('SELECT receipt_json FROM history_metadata_usage')[0][0])))
        rows=self.q("SELECT step,status,receipt_json FROM history_metadata_steps WHERE step!='directory'")
        self.assertEqual(len(rows),4)
        for period,status,packed in rows:
            self.assertEqual(status,'EARLIEST_METADATA_OBSERVED');x=json.loads(packed)
            self.assertEqual(x['body_sha256'],hashlib.sha256(base64.b64decode(x['raw_response_b64'])).hexdigest())
            self.assertEqual(x['price_rights_review'],'NOT_VERIFIED');self.assertEqual(x['usage_receipt_sha256'],usage_pin)
            self.assertEqual(x['native_calendar'] if 'native_calendar' in x else x['calendar_review'],'NOT_VERIFIED')
        n=len(self.f.calls);self.assertEqual(self.runit()['status'],'HISTORY_METADATA_NO_PENDING');self.assertEqual(len(self.f.calls),n)
        self.assertEqual(self.f.report.read_bytes(),b'healthy unchanged report')
    def test_unknown_partial_resume_and_bad_fields(self):
        self.fail=True;r=self.runit();self.assertEqual(r['status'],'HISTORY_METADATA_STOP_PRESERVE_ATTEMPTS')
        self.fail=False;self.bad=True;r=self.runit();self.assertEqual(r['status'],'HISTORY_METADATA_BATCH_COMPLETE',r)
        self.assertEqual(self.q("SELECT status FROM history_metadata_steps WHERE step='MN'"),[('ATTEMPTED_UNKNOWN',)])
        self.assertEqual(self.q("SELECT count(*) FROM history_metadata_steps WHERE status='REJECTED_METADATA'"),[(3,)])
        self.assertEqual(sum(params.get('interval')=='1month' for _,params in self.f.calls),1)
    def test_provider_quota_and_checkpoint_stop(self):
        self.usage=650;r=self.runit();self.assertEqual(r['actual_requests'],1);self.assertEqual(r['status'],'HISTORY_METADATA_STOP_PRESERVE_ATTEMPTS')
        self.usage=0;n=len(self.f.calls);r=self.runit(publish_intent=lambda:None)
        self.assertEqual(r['status'],'HISTORY_METADATA_STOP_PRESERVE_ATTEMPTS');self.assertEqual(len(self.f.calls),n)
    def test_higher_plan_never_queries_earliest(self):
        self.higher=True;r=self.runit();self.assertEqual(r['new_metadata'],1)
        self.assertEqual(len(self.f.calls),2);self.assertEqual(self.q("SELECT status FROM history_metadata_steps"),[('HIGHER_OR_UNKNOWN_PLAN',)])

    def test_new_fx_metadata_resumes_without_replaying_old_scope(self):
        self.assertEqual(self.runit()['new_metadata'],5)
        n=len(self.f.calls)
        roster={'G18':'EUR/JPY','G04':'EUR/USD'}
        r=self.runit(roster=roster,max_seconds=1200)
        self.assertEqual(r['new_metadata'],5)
        self.assertEqual(r['price_requests'],0)
        self.assertEqual({p.get('symbol') for path,p in self.f.calls[n:] if path!='/api_usage'},{'EUR/USD'})
        self.assertEqual(self.q("SELECT asset,count(*) FROM history_metadata_steps GROUP BY asset ORDER BY asset"),[('G04',5),('G18',5)])
        n=len(self.f.calls)
        self.assertEqual(self.runit(roster=roster)['status'],'HISTORY_METADATA_NO_PENDING')
        self.assertEqual(len(self.f.calls),n)
