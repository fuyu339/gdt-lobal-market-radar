"""Actual synthetic transport daily core + post-report bounded expansion."""
import json,sqlite3,unittest,io
from contextlib import redirect_stdout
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
            initial_manifest=[];progress=io.StringIO()
            class Combined(MetaFake):
                def send(self,path,params,key):
                    if path in ('/symbol_search','/earliest_timestamp') or (path=='/time_series' and params.get('symbol')=='GBP/CAD' and not initial_manifest):
                        if not initial_manifest:
                            if json.loads(progress.getvalue().strip())!={'status':'PRIVATE_REPORT_COMMITTED','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}:raise AssertionError('REPORT_PROGRESS_MISSING_OR_LEAK')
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
                with patch.object(c,'now',f.now),patch.object(c.time,'sleep',f.wait),patch.object(c,'_send',f.send),redirect_stdout(progress):
                    return daily.run(path,store,key,now=f.t,allow_new=allow_new,capture=c.collect_batches,assets=('G18',),enable_registered_expansion=True,advance_registered_expansion=True,report_committed=daily._hosted_report_committed)
            r=run(root/'one',True)
            self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE');self.assertEqual(r['expansion_coverage']['not_run'],list(sorted('G'+str(i) for i in range(31,38))))
            self.assertEqual([s['stage'] for s in r['after_report_expansion']['stages']],['metadata','metadata','metadata','metadata','metadata','first_read'])
            self.assertEqual(r['after_report_expansion']['status'],'OPTIONAL_EXPANSION_RECORDED')
            self.assertTrue(initial_manifest)
            _,final=b.latest(store,daily.DATA)
            for name in initial_manifest[0]['files']:
                if name not in initial_manifest[0]['databases'] or name==daily.EXTRA[-1]:
                    self.assertEqual(initial_manifest[0]['files'][name],final['files'][name])
            self.assertEqual({q.get('symbol') for _,route,q in f.calls if route=='/time_series'},{'EUR/JPY','GBP/CAD'})
            self.assertEqual([q['symbol'] for _,route,q in f.calls if route=='/symbol_search'],['GBP/CAD','GBP/CHF','CAD/CHF','AUD/CAD','NZD/CAD','AUD/CHF','NZD/CHF','BTC/USDT','ETH/USDT','DXY'])
            before=len(f.calls);self.assertEqual(run(root/'same')['status'],'ALREADY_COMPLETE_CLOUD_BACKUP');self.assertEqual(len(f.calls),before)
            f.t+=timedelta(days=1);calls=0
            r2=run(root/'next')
            self.assertEqual(r2['status'],'PRIVATE_DAILY_COMPLETE');self.assertEqual(r2['expansion_coverage']['admitted'],['G31'])
            self.assertEqual(r2['after_report_expansion']['status'],'NO_PENDING_REGISTERED_EXPANSION')
            self.assertEqual(r2['report']['status'],'PRIVATE_PERSONAL_REPORT_WRITTEN');self.assertEqual(r2['report']['formal_net_RR'],'UNKNOWN')
    def test_unregistered_automatically_collects_only_metadata_not_prices(self):
        h=__import__('tests.test_hybrid_personal_daily',fromlist=['PersonalDaily']).PersonalDaily();h.setUp();self.addCleanup(h.doCleanups)
        f=MetaFake();f.t=f.t.replace(hour=1,minute=3)-timedelta(days=3)
        class DirectoryOnly(MetaFake):
            def send(self,path,params,key):
                # Ordinary approved 12 route is generated by fixture; any
                # expansion OHLC is an error without the actual registration.
                if path=='/time_series':raise AssertionError('EXPANSION_PRICE_WITHOUT_RIGHTS')
                self.assert_manifest()
                return super().send(path,params,key)
            def assert_manifest(self):
                if b.latest(h.store,daily.DATA) is None:raise AssertionError('REPORT_NOT_COMMITTED')
        f=DirectoryOnly();f.t=f.t.replace(hour=1,minute=3)-timedelta(days=3)
        def old_capture(root,**kwargs):
            if kwargs.get('metadata_batch'):
                return c.collect_batches(root,**kwargs)
            return h.capture(root,**kwargs)
        with patch.object(c,'now',f.now),patch.object(c.time,'sleep',f.wait),patch.object(c,'_send',f.send):
            r=daily.run(h.root/'first',h.store,lambda:'SYNTHETIC_FIXTURE_ONLY',now=f.t,allow_new=True,capture=old_capture,scan=h.scan,archive_report=lambda o,r:list(o.iterdir()),assets=('G18',),enable_registered_expansion=True,advance_registered_expansion=True)
        self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE');self.assertEqual(r['expansion_registration'],'UNREGISTERED')
        self.assertEqual(r['after_report_expansion']['status'],'METADATA_RECORDED_PRICE_NOT_RUN')
        self.assertEqual(r['after_report_expansion']['price_rights'],'UNREGISTERED')
        self.assertEqual(len([q for _,route,q in f.calls if route=='/symbol_search']),10)
        self.assertFalse(any(route=='/earliest_timestamp' and q['symbol'] in ('BTC/USDT','ETH/USDT') for _,route,q in f.calls))
        self.assertEqual(len(r['catalog_coverage']),69)
        status={v['asset']:v['status'] for v in r['catalog_coverage']}
        self.assertEqual(status['G30'],'NOT_RUN_FROZEN_G30');self.assertEqual(status['G04'],'NOT_RUN_FROZEN_SCIENTIFIC_SCOPE')
        self.assertEqual(status['G15'],'METADATA_ONLY_PRICE_NOT_RUN_EXCHANGE_CALENDAR_RIGHTS_UNVERIFIED')
        self.assertEqual(len([q for _,route,q in f.calls if route=='/time_series']),0)
        with sqlite3.connect(h.root/'first'/'data'/daily.EXTRA[0]) as q:
            self.assertEqual(q.execute('SELECT count(*) FROM expansion_metadata WHERE status=?',('METADATA_COMPLETE_PRICE_RIGHTS_UNVERIFIED',)).fetchone()[0],7)
            crypto=q.execute('SELECT asset,status,receipt FROM expansion_metadata WHERE asset IN (?,?) ORDER BY asset',('G15','G16')).fetchall()
            self.assertEqual([x[0] for x in crypto],['G15','G16']);self.assertTrue(all(x[1]=='CATALOG_DIRECTORY_CANDIDATE_PRICE_NOT_RUN' and json.loads(x[2])['price_reads']=='NOT_RUN' and json.loads(x[2])['directory']['source_identity']=='UNVERIFIED' for x in crypto))
        # Next ordinary day metadata is already persisted, so no replay.
        f.t+=timedelta(days=1);n=len(f.calls)
        with patch.object(c,'now',f.now),patch.object(c.time,'sleep',f.wait),patch.object(c,'_send',f.send):
            r2=daily.run(h.root/'next',h.store,lambda:'SYNTHETIC_FIXTURE_ONLY',now=f.t,capture=old_capture,scan=h.scan,archive_report=lambda o,r:list(o.iterdir()),assets=('G18',),enable_registered_expansion=True,advance_registered_expansion=True)
        self.assertEqual(r2['after_report_expansion']['status'],'NO_PENDING_METADATA_PRICE_NOT_RUN');self.assertEqual(len(f.calls),n)
    def test_offline_package_requires_actual_review_binding(self):
        import base64
        from src.collectors import hybrid_personal_expansion_rights as rights
        with TemporaryDirectory() as d:
            root=Path(d);store=b.LocalStore(root/'remote');f=Fake()
            obj=policy(root,f.t,store)
            evidence=[]
            for k in ('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'):
                path=root/k;path.write_bytes(base64.b64decode(obj[k]));path.chmod(0o600);evidence.append(path)
            out=root/rights.REGISTRY_NAME
            evidence[-1].write_bytes(b'wrong reviewer receipt')
            with self.assertRaisesRegex(ValueError,'EXPANSION_EVIDENCE_BINDING'):rights.prepare_registration(*evidence,out,now=f.t)
            self.assertFalse(out.exists())
            evidence[-1].write_bytes(base64.b64decode(obj['review_evidence_b64']))
            res=rights.prepare_registration(*evidence,out,now=f.t)
            self.assertFalse(res['authorization_created']);self.assertFalse(res['uploaded'])
            self.assertEqual(json.loads(out.read_bytes()),obj)
