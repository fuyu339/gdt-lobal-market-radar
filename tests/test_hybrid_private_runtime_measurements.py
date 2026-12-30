"""Private operational telemetry; no additional provider or public disclosure."""
import json,unittest
from src.research_simplified import hybrid_personal_daily as daily,hybrid_simple_backup as b
class PrivateRuntimeMeasurements(unittest.TestCase):
    def test_private_summary_measures_stages_and_stays_immutable(self):
        from tests.test_hybrid_personal_daily import PersonalDaily
        h=PersonalDaily();h.setUp();self.addCleanup(h.doCleanups)
        calls=[]
        def scan(*args):
            calls.append(1)
            return dict(h.scan(*args),runtime_metrics={'core_total_seconds':0.25,'report_write_seconds':0.05})
        r=daily.run(h.root/'first',h.store,lambda:None,now=h.now,allow_new=True,capture=h.capture,scan=scan,archive_report=lambda o,r:list(o.iterdir()))
        self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE')
        t=r['runtime_measurements']
        self.assertTrue(all(t[k]>=0 for k in ('hydrate_seconds','daily_capture_seconds','scan_and_report_seconds','archive_and_verify_seconds')))
        self.assertTrue(all(t[k]>0 for k in ('peak_process_RSS_bytes','disk_free_before_bytes','local_db_bytes','archive_physical_file_bytes')))
        self.assertGreaterEqual(r['backup']['measured_publish_seconds'],0)
        _,m=b.latest(h.store,daily.DATA);name=next(k for k in m['files'] if k.endswith('.run-summary.json'))
        target=h.root/'summary.json';b.reconstruct(h.store,m,name,target);before=target.read_bytes()
        saved=json.loads(before);self.assertEqual(saved['runtime_measurements'],t);self.assertEqual(saved['report']['runtime_metrics']['core_total_seconds'],0.25)
        r2=daily.run(h.root/'new',h.store,lambda:None,now=h.now,capture=h.capture,scan=scan,archive_report=lambda o,r:list(o.iterdir()))
        self.assertEqual(r2['status'],'ALREADY_COMPLETE_CLOUD_BACKUP')
        self.assertEqual(len(calls),1);self.assertEqual(b.latest(h.store,daily.DATA)[1],m)
