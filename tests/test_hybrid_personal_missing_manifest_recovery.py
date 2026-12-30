"""Synthetic provider transport, real SQLite, and independent local store hosts."""
from contextlib import closing
from datetime import datetime,timedelta,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json,sqlite3
from src.collectors import hybrid_personal_collector as c
from src.research_simplified import hybrid_personal_daily as d
from src.research_simplified import hybrid_simple_backup as b
from src.research_simplified import hybrid_simple_mac_recovery as r

class MissingManifest(TestCase):
    def setUp(self):
        self.t=TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name);self.cloud=b.private(self.root/'cloud')
        self.mac=b.private(self.root/'mac');self.original=b.LocalStore(self.root/'original')
        self.lost=b.LocalStore(self.root/'lost');self.stamp=datetime.now(timezone.utc)-timedelta(days=1)
        self.calls=[]
        def daily(root,store,key,*,allow_new=False):
            return d.run(root,store,key,allow_new=allow_new,now=self.stamp,assets=('G18','G19'),
                capture=c.collect_batches,scan=self.scan,archive_report=lambda o,_:list(o.iterdir()))
        self.daily=daily
        with patch.object(c,'now',lambda:self.stamp),patch.object(c,'_send',self.send):
            self.assertEqual(daily(self.cloud,self.original,lambda:'SYNTHETIC_FIXTURE_ONLY',allow_new=True)['status'],'PRIVATE_DAILY_COMPLETE')
        self.assertEqual(len(self.calls),5)
        self.assertEqual(b.pull(self.mac,self.original,d.DATA)['status'],'MAC_DAILY_BACKUP_OK')
        with closing(sqlite3.connect(self.cloud/'data'/d.EXTRA[0])) as q:
            self.known=q.execute('select id,start_utc,kind,outcome from debits order by id').fetchall()
        self.stamp=datetime.now(timezone.utc)
        self.calls.clear()
    def scan(self,root,assets,output):
        output.mkdir(mode=0o700);b.write(output/'synthetic-report.json',b'{}')
        return {'status':'PRIVATE_PERSONAL_REPORT_WRITTEN','total_candidates':0}
    def send(self,path,params,key):
        self.calls.append(path)
        if path=='/api_usage':
            obj=dict(plan_category='basic',current_usage=0,plan_limit=8,daily_usage=10,plan_daily_limit=800,timestamp=self.stamp.strftime('%Y-%m-%d %H:%M:%S'))
        else:
            obj={'status':'ok','meta':{'symbol':params['symbol'],'interval':params['interval']},'values':[{'datetime':params['end_date'],'open':'1','high':'2','low':'1','close':'1'}]}
        return json.dumps(obj).encode(),self.stamp
    def stage(self):
        self.assertIsNone(b.latest(self.lost,d.DATA))
        self.assertEqual(r.stage(self.mac,self.lost,d.DATA,d.EXTRA,no_active_job=lambda:True)['status'],'MAC_RECOVERY_STAGED')
    def test_confirmed_loss_restores_known_debits_provider_then_fresh_price(self):
        self.stage();fresh=b.private(self.root/'fresh')
        with patch.object(c,'now',lambda:self.stamp),patch.object(c,'_send',self.send):
            ans=r.cloud_receive_and_run(fresh,self.lost,lambda:'SYNTHETIC_FIXTURE_ONLY',run_daily=self.daily)
        self.assertEqual(ans['status'],'PRIVATE_DAILY_COMPLETE')
        self.assertEqual(ans['recovery_status'],'CLOUD_RECOVERY_COMMITTED')
        self.assertEqual(self.calls[0],'/api_usage');self.assertEqual(self.calls.count('/api_usage'),1)
        self.assertIn('/time_series',self.calls)
        with closing(sqlite3.connect(fresh/'data'/d.EXTRA[0])) as q:
            actual=q.execute('select id,start_utc,kind,outcome from debits order by id').fetchall()
            self.assertEqual(actual[:len(self.known)],self.known)
            self.assertEqual(q.execute('select state,known_debits from quota_recovery_gap').fetchone(),('PROVIDER_USAGE_REVERIFIED',len(self.known)))
        _,manifest=b.latest(self.lost,d.DATA)
        self.assertEqual(len([k for k in manifest['files'] if k.endswith('.run-summary.json')]),1)
        again=b.private(self.root/'again')
        n=len(self.calls)
        with patch.object(c,'now',lambda:self.stamp),patch.object(c,'_send',self.send):
            self.assertEqual(r.cloud_receive_and_run(again,self.lost,lambda:'SYNTHETIC_FIXTURE_ONLY',run_daily=self.daily)['status'],'ALREADY_COMPLETE_CLOUD_BACKUP')
        self.assertEqual(len(self.calls),n)
    def test_invalid_provider_usage_no_price_keeps_gap_and_prior(self):
        self.stage();fresh=b.private(self.root/'fresh')
        def malformed(path,params,key):
            self.calls.append(path)
            return b'{}',self.stamp
        with patch.object(c,'now',lambda:self.stamp),patch.object(c,'_send',malformed):
            self.assertEqual(r.cloud_receive_and_run(fresh,self.lost,lambda:'SYNTHETIC_FIXTURE_ONLY',run_daily=self.daily)['status'],'PRIVATE_DAILY_COMPLETE')
        self.assertEqual(self.calls,['/api_usage'])
        with closing(sqlite3.connect(fresh/'data'/d.EXTRA[0])) as q:
            self.assertEqual(q.execute('select state,known_debits from quota_recovery_gap').fetchone(),('AWAITING_PROVIDER_USAGE',len(self.known)))
            self.assertEqual(q.execute('select id,start_utc,kind,outcome from debits order by id').fetchall()[:len(self.known)],self.known)
    def test_new_valid_cloud_generation_wins(self):
        self.stage()
        b.publish(self.cloud,self.lost,d.DATA,extra_databases=d.EXTRA)
        before=b.latest(self.lost,d.DATA)[0]
        fresh=b.private(self.root/'fresh')
        self.assertEqual(r.receive_latest(fresh,self.lost,d.DATA,d.EXTRA)['status'],'VALID_CLOUD_DATA_NOT_OVERWRITTEN')
        self.assertEqual(b.latest(self.lost,d.DATA)[0],before)
        self.assertEqual(self.calls,[])
