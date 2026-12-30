"""Actual synthetic transport daily core + post-report bounded expansion."""
import json,sqlite3,unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import datetime,timedelta
from unittest.mock import patch
from tests.test_hybrid_personal_expansion_daily import policy
from tests.test_hybrid_personal_metadata_expansion import MetaFake
from tests.test_hybrid_personal_batch import Fake
from src.collectors import hybrid_personal_collector as c
from src.research_simplified import hybrid_personal_daily as daily,hybrid_simple_backup as b

class PostReportExpansion(unittest.TestCase):
    def test_post_report_remaining_quota_then_next_daily_automatic_scan(self):
        with TemporaryDirectory() as d:
            root=Path(d);store=b.LocalStore(root/'remote')
            initial_manifest=[]
            class Combined(MetaFake):
                def send(self,path,params,key):
                    if path in ('/symbol_search','/earliest_timestamp') or (path=='/time_series' and params.get('symbol')=='GBP/CAD' and not initial_manifest):
                        if not initial_manifest:
                            latest=b.latest(store,daily.DATA)
                            if latest is None:raise AssertionError('REPORT_NOT_COMMITTED')
                            initial_manifest.append(latest[1])
                    if path!='/time_series':return super().send(path,params,key)
                    raw,t=Fake.send(self,path,params,key)
                    obj=json.loads(raw);fmt='%Y-%m-%d' if params['interval']=='1day' else '%Y-%m-%d %H:%M:%S'
                    end=datetime.fromisoformat(params['end_date']);start=datetime.fromisoformat(params['start_date']);step=timedelta(days=1) if params['interval']=='1day' else timedelta(hours=4)
                    obj['values']=[{'datetime':(end-step*n).strftime(fmt),'open':'1.10','high':'1.20','low':'1.00','close':'1.11'} for n in range(min(250,int((end-start)/step)+1)-1,-1,-1)]
                    return json.dumps(obj).encode(),t
            f=Combined();f.t=f.t.replace(hour=1,minute=3)-timedelta(days=3)
            policy(root,f.t,store)
            calls=0
            def key():
                nonlocal calls
                calls+=1
                self.assertEqual(calls,1,'cloud credential consumed twice')
                return 'SYNTHETIC_FIXTURE_ONLY'
            def run(path,allow_new=False):
                with patch.object(c,'now',f.now),patch.object(c.time,'sleep',f.wait),patch.object(c,'_send',f.send):
                    return daily.run(path,store,key,now=f.t,allow_new=allow_new,capture=c.collect_batches,assets=('G18',),enable_registered_expansion=True,advance_registered_expansion=True)
            r=run(root/'one',True)
            self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE');self.assertEqual(r['expansion_coverage']['not_run'],list(sorted('G'+str(i) for i in range(31,38))))
            self.assertEqual([s['stage'] for s in r['after_report_expansion']['stages']],['metadata','first_read'])
            self.assertEqual(r['after_report_expansion']['status'],'OPTIONAL_EXPANSION_RECORDED')
            self.assertTrue(initial_manifest)
            _,final=b.latest(store,daily.DATA)
            for name in initial_manifest[0]['files']:
                if name not in initial_manifest[0]['databases'] or name==daily.EXTRA[-1]:
                    self.assertEqual(initial_manifest[0]['files'][name],final['files'][name])
            self.assertEqual({q.get('symbol') for _,route,q in f.calls if route=='/time_series'},{'EUR/JPY','GBP/CAD'})
            self.assertEqual([q['symbol'] for _,route,q in f.calls if route=='/symbol_search'],['GBP/CAD'])
            before=len(f.calls);self.assertEqual(run(root/'same')['status'],'ALREADY_COMPLETE_CLOUD_BACKUP');self.assertEqual(len(f.calls),before)
            f.t+=timedelta(days=1);calls=0
            r2=run(root/'next')
            self.assertEqual(r2['status'],'PRIVATE_DAILY_COMPLETE');self.assertEqual(r2['expansion_coverage']['admitted'],['G31'])
            self.assertEqual(r2['after_report_expansion']['status'],'NO_PENDING_REGISTERED_EXPANSION')
            self.assertEqual(r2['report']['status'],'PRIVATE_PERSONAL_REPORT_WRITTEN');self.assertEqual(r2['report']['formal_net_RR'],'UNKNOWN')
    def test_unregistered_default_does_not_start_optional(self):
        from tests.test_hybrid_personal_daily import PersonalDaily
        h=PersonalDaily();h.setUp();self.addCleanup(h.doCleanups)
        with patch('src.research_simplified.hybrid_personal_expansion_after_report.advance') as advance:
            r=daily.run(h.root/'first',h.store,lambda:None,now=h.now,allow_new=True,capture=h.capture,scan=h.scan,archive_report=lambda o,r:list(o.iterdir()),assets=('G18',),enable_registered_expansion=True,advance_registered_expansion=True)
            self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE');self.assertEqual(r['expansion_registration'],'UNREGISTERED');advance.assert_not_called()
