"""Synthetic network seam and clock for ordinary cloud batch collection."""
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timedelta,timezone
import json,sqlite3,unittest
from unittest.mock import patch
from src.collectors import hybrid_personal_collector as c

class Fake:
    def __init__(self,bad=None,unknown=None,baseline=0):
        self.t=datetime(2026,12,30,12,0,tzinfo=timezone.utc)
        self.calls=[];self.waits=[];self.bad=bad;self.unknown=unknown;self.baseline=baseline
    def now(self):return self.t
    def wait(self,n):self.waits.append(n);self.t+=timedelta(seconds=n)
    def send(self,path,params,key):
        self.calls.append((self.t,path,dict(params)))
        if path=='/api_usage':
            obj=dict(plan_category='basic',current_usage=0,plan_limit=8,daily_usage=self.baseline,plan_daily_limit=800,timestamp=self.t.strftime('%Y-%m-%d %H:%M:%S'))
        else:
            if params['symbol']==self.unknown:raise ValueError('PERSONAL_NETWORK_OR_HTTP_STOP')
            rows=[] if params['symbol']==self.bad else [{'datetime':params['end_date'],'open':'1','high':'2','low':'1','close':'1'}]
            obj={'status':'ok','meta':{'symbol':params['symbol'],'interval':params['interval']},'values':rows}
        return json.dumps(obj).encode(),self.t
    def run(self,d,**kw):
        with patch.object(c,'now',self.now),patch.object(c.time,'sleep',self.wait),patch.object(c,'_send',self.send):
            return c.collect_batches(Path(d),credential_getter=lambda:'SYNTHETIC_FIXTURE_ONLY',**kw)

class BatchTest(unittest.TestCase):
    def test_twelve_groups_quota_and_hydrated_replay(self):
        with TemporaryDirectory() as d:
            f=Fake();f.t+=timedelta(minutes=3);r=f.run(d)
            self.assertEqual(r['status'],'PERSONAL_CAPTURE_COMPLETE')
            self.assertEqual(r['actual_requests'],25)
            self.assertEqual(len(r['batch_groups']),6)
            self.assertEqual(len({(q['symbol'],q['interval']) for _,p,q in f.calls if p=='/time_series'}),24)
            for t,_,_ in f.calls:self.assertLessEqual(sum(t-timedelta(seconds=60)<s<=t for s,_,_ in f.calls),7)
            self.assertLessEqual(sum(f.waits),240)
            # Same close labels after hydration: no request incl usage probe.
            before=len(f.calls);r2=f.run(d)
            self.assertEqual(r2['actual_requests'],0);self.assertEqual(len(f.calls),before)
            with sqlite3.connect(Path(d)/'current-product.sqlite') as db:
                self.assertEqual(db.execute('SELECT count(*) FROM captures').fetchone()[0],24)
    def test_newly_mature_h4_slot_after_batch_wait_is_not_replay(self):
        with TemporaryDirectory() as d:
            f=Fake();r=f.run(d)
            self.assertEqual(r['actual_requests'],25)
            original={(q['symbol'],q['interval'],q['end_date']) for _,p,q in f.calls if p=='/time_series'}
            before=len(f.calls);next_run=f.run(d)
            self.assertEqual(next_run['actual_requests'],13)
            added={(q['symbol'],q['interval'],q['end_date']) for _,p,q in f.calls[before:] if p=='/time_series'}
            self.assertEqual(len(added),12)
            self.assertTrue(all(q[1]=='4h' for q in added))
            self.assertFalse(original&added)
            before=len(f.calls)
            self.assertEqual(f.run(d)['actual_requests'],0)
            self.assertEqual(len(f.calls),before)
    def test_delayed_terminal_label_does_not_repeat_narrower_window(self):
        with TemporaryDirectory() as d:
            f=Fake()
            original=f.send
            def delayed(path,params,key):
                raw,t=original(path,params,key)
                if path=='/time_series' and params['interval']=='1day':
                    obj=json.loads(raw)
                    obj['values'][0]['datetime']=(datetime.fromisoformat(params['end_date'])-timedelta(days=1)).date().isoformat()
                    raw=json.dumps(obj).encode()
                return raw,t
            f.send=delayed
            first=f.run(d,assets=('G18','G19'))
            self.assertEqual(first['actual_requests'],5)
            before=len(f.calls)
            next_run=f.run(d,assets=('G18','G19'))
            self.assertEqual(next_run['actual_requests'],0)
            self.assertEqual(next_run['status'],'PERSONAL_CAPTURE_PARTIAL')
            self.assertEqual(len(f.calls),before)
            self.assertEqual(sum(x.get('status')=='SOURCE_WINDOW_ALREADY_ATTEMPTED_LABEL_MISSING' for x in next_run['pages']),2)
            f.t+=timedelta(days=1)
            self.assertGreater(f.run(d,assets=('G18','G19'))['actual_requests'],0)
    def test_isolate_known_data_errors_stop_unknown(self):
        with TemporaryDirectory() as d:
            f=Fake(bad='EUR/JPY');r=f.run(d,assets=('G18','G19'))
            self.assertEqual(r['status'],'PERSONAL_CAPTURE_PARTIAL')
            self.assertEqual(r['actual_requests'],5)
            self.assertEqual(len([x for x in r['pages'] if x.get('status')=='EMPTY_OR_TRUNCATED_PAGE_STOP']),2)
        with TemporaryDirectory() as d:
            f=Fake(unknown='EUR/JPY');r=f.run(d)
            self.assertEqual(r['status'],'PERSONAL_NETWORK_OR_HTTP_STOP')
            self.assertEqual(r['actual_requests'],2)
            with sqlite3.connect(Path(d)/'personal-quota.sqlite') as db:
                self.assertEqual(db.execute("SELECT count(*) FROM debits WHERE outcome='ATTEMPTED'").fetchone()[0],1)
    def test_defer_limits_without_scope_predebit(self):
        with TemporaryDirectory() as d:
            f=Fake();r=f.run(d,max_wait_seconds=0)
            self.assertEqual(r['status'],'PERSONAL_MINUTE_QUOTA_DEFER')
            self.assertLessEqual(r['actual_requests'],7);self.assertEqual(f.waits,[])
            with sqlite3.connect(Path(d)/'current-product.sqlite') as db:
                self.assertEqual(db.execute('SELECT count(*) FROM attempts').fetchone()[0],r['actual_requests']-1)
        with TemporaryDirectory() as d:
            f=Fake(baseline=679);r=f.run(d)
            self.assertEqual(r['status'],'PERSONAL_PROVIDER_QUOTA_STOP');self.assertEqual(r['actual_requests'],1)
