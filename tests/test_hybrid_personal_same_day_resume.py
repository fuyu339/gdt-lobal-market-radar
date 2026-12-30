import sqlite3,unittest
from contextlib import closing
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from src.research_simplified import hybrid_personal_daily as d,hybrid_simple_backup as b
from src.collectors import hybrid_personal_collector as c
from tests.test_hybrid_personal_metadata_expansion import MetaFake
from tests.test_hybrid_personal_batch import Fake
from tests.test_hybrid_personal_expansion_daily import policy
class Combined(MetaFake):
    def send(self,path,params,key):
        return Fake.send(self,path,params,key) if path=='/time_series' else super().send(path,params,key)
class SameDayResume(unittest.TestCase):
    def setUp(self):
        self.t=TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name);self.store=b.LocalStore(self.root/'remote');self.f=Combined();self.f.t=self.f.t.replace(hour=1,minute=10)
        self.scans=0
    def scan(self,root,assets,output,**kw):
        self.scans+=1;self.assertEqual(self.scans,1,'second scan forbidden')
        output.mkdir(mode=0o700);b.write(output/'private-report.json',b'{"fixed_synthetic_report":true}')
        return {'status':'PRIVATE_PERSONAL_REPORT_WRITTEN','total_candidates':0}
    def run_daily(self,path,allow_new=False):
        with patch.object(c,'now',self.f.now),patch.object(c.time,'sleep',self.f.wait),patch.object(c,'_send',self.f.send):
            return d.run(self.root/path,self.store,lambda:'SYNTHETIC_FIXTURE_ONLY',now=self.f.t,allow_new=allow_new,capture=c.collect_batches,scan=self.scan,archive_report=lambda o,r:list(o.iterdir()),assets=('G18',),enable_registered_expansion=True,advance_registered_expansion=True)
    def manifest(self):return b.latest(self.store,d.DATA)[1]
    def assert_report_same(self,before,after):
        self.assertEqual(set(before['files']),set(after['files']))
        for key in before['files']:
            if key not in before['databases'] or key==d.EXTRA[-1]:self.assertEqual(before['files'][key],after['files'][key])
    def test_partial_metadata_resume_no_replay_and_report_immutable(self):
        self.f.unknown='GBP/CAD'
        first=self.run_daily('one',True);self.assertEqual(first['status'],'PRIVATE_DAILY_COMPLETE')
        self.assertEqual(first['after_report_expansion']['status'],'OPTIONAL_EXPANSION_DEFERRED_REPORT_PRESERVED')
        previous=self.manifest();n=len(self.f.calls);self.f.unknown=None
        second=self.run_daily('two');self.assertEqual(second['status'],'ALREADY_COMPLETE_CLOUD_BACKUP')
        self.assertEqual(second['after_report_expansion']['status'],'METADATA_RECORDED_PRICE_NOT_RUN')
        self.assertEqual(self.scans,1);added=self.f.calls[n:]
        self.assertTrue(added);self.assertFalse(any(route=='/time_series' or q.get('symbol')=='GBP/CAD' for _,route,q in added))
        self.assert_report_same(previous,self.manifest())
        with closing(sqlite3.connect(self.root/'two'/'data'/d.EXTRA[0])) as q:
            self.assertEqual({a for a, in q.execute("SELECT asset FROM expansion_metadata")}, {'G01','G15','G16',*(f'G{i}' for i in range(31,38))})
            self.assertEqual(q.execute("SELECT status FROM expansion_metadata WHERE asset='G31'").fetchone()[0],'ATTEMPTED_UNKNOWN')
            self.assertEqual(q.execute("SELECT count(*) FROM debits WHERE outcome='ATTEMPTED'").fetchone()[0],1)
        n=len(self.f.calls);third=self.run_daily('three');self.assertEqual(third['status'],'ALREADY_COMPLETE_CLOUD_BACKUP');self.assertEqual(len(self.f.calls),n)
    def test_late_registration_permits_only_new_price_scopes(self):
        first=self.run_daily('one',True);self.assertEqual(first['status'],'PRIVATE_DAILY_COMPLETE')
        previous=self.manifest();n=len(self.f.calls);policy(self.root,self.f.t,self.store)
        second=self.run_daily('two');self.assertEqual(second['status'],'ALREADY_COMPLETE_CLOUD_BACKUP')
        self.assertEqual(second['after_report_expansion']['status'],'OPTIONAL_EXPANSION_RECORDED')
        self.assertEqual([(q['symbol'],q['interval']) for _,route,q in self.f.calls[n:] if route=='/time_series'],[('GBP/CAD','1day'),('GBP/CAD','4h')])
        self.assert_report_same(previous,self.manifest());self.assertEqual(self.scans,1)
        n=len(self.f.calls);self.run_daily('three');self.assertEqual(len(self.f.calls),n)
    def test_corrupt_committed_report_blocks_resume_before_network(self):
        self.f.unknown='GBP/CAD';self.run_daily('one',True);previous=self.manifest()
        key=next(k for k in previous['files'] if k.endswith('.run-summary.json'))
        segment,_=previous['files'][key]['segments'][0]
        path=self.store.root/(b.PREFIX+'chunk-'+segment);path.write_bytes(b'corrupt')
        n=len(self.f.calls);r=self.run_daily('two');self.assertEqual(r['status'],'ALREADY_COMPLETE_CLOUD_BACKUP')
        self.assertEqual(r['after_report_expansion']['status'],'OPTIONAL_EXPANSION_BLOCKED_REPORT_PRESERVED');self.assertEqual(len(self.f.calls),n);self.assertEqual(self.scans,1)
    def test_provider_quota_stop_then_later_free_capacity_resumes(self):
        self.f.unknown='GBP/CAD';self.run_daily('one',True)
        previous=self.manifest();self.f.unknown=None;self.f.baseline=680
        n=len(self.f.calls);second=self.run_daily('two')
        self.assertEqual(second['status'],'ALREADY_COMPLETE_CLOUD_BACKUP')
        self.assertEqual(second['after_report_expansion']['status'],'OPTIONAL_EXPANSION_DEFERRED_REPORT_PRESERVED')
        self.assertTrue(all(route=='/api_usage' for _,route,_ in self.f.calls[n:]))
        self.assert_report_same(previous,self.manifest())
        # A fresh observed free-quota reading, not a reset of prior ledger.
        self.f.baseline=0;n=len(self.f.calls);third=self.run_daily('three')
        self.assertEqual(third['after_report_expansion']['status'],'METADATA_RECORDED_PRICE_NOT_RUN')
        self.assertFalse(any(route=='/time_series' or q.get('symbol')=='GBP/CAD' for _,route,q in self.f.calls[n:]))
        self.assertEqual(self.scans,1);self.assert_report_same(previous,self.manifest())
    def test_existing_local_generation_must_match_cloud_before_resume(self):
        self.f.unknown='GBP/CAD';self.run_daily('one',True)
        previous=self.manifest();self.f.unknown=None;n=len(self.f.calls)
        # Same valid local DB can continue without repeating the report.
        r=self.run_daily('one');self.assertEqual(r['after_report_expansion']['status'],'METADATA_RECORDED_PRICE_NOT_RUN')
        self.assert_report_same(previous,self.manifest());self.assertEqual(self.scans,1)
        self.assertGreater(len(self.f.calls),n)
        # A stale or changed local ledger cannot send from uncertain state.
        with closing(sqlite3.connect(self.root/'one'/'data'/d.EXTRA[0])) as q:
            with q:q.execute("UPDATE debits SET outcome='ATTEMPTED' WHERE id=1")
        n=len(self.f.calls);r=self.run_daily('one')
        self.assertEqual(r['after_report_expansion']['status'],'OPTIONAL_EXPANSION_BLOCKED_REPORT_PRESERVED')
        self.assertEqual(len(self.f.calls),n)
