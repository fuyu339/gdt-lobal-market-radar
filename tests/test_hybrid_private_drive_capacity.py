import unittest,json
from unittest.mock import patch
from urllib.parse import urlparse,parse_qs
from src.research_simplified.hybrid_simple_backup import DriveStore
class PrivateDriveCapacity(unittest.TestCase):
    def test_aggregate_quota_only_strict_unknown_and_no_scope_expansion(self):
        s=DriveStore.__new__(DriveStore);s.token='SYNTHETIC_ONLY'
        with patch.object(s,'_request',return_value=b'{"storageQuota":{"limit":"15000000000","usage":"1000000000"}}') as get:
            r=s.storage_capacity();method,url=get.call_args.args
            self.assertEqual(method,'GET');self.assertEqual(urlparse(url).path,'/drive/v3/about')
            self.assertEqual(parse_qs(urlparse(url).query),{'fields':['storageQuota(limit,usage)']})
            self.assertEqual(get.call_args.kwargs,{'limit':4096,'timeout':5})
            self.assertEqual(r['available_bytes'],14000000000)
        with patch.object(s,'_request',return_value=b'{"storageQuota":{"usage":"123"}}'):
            self.assertIsNone(s.storage_capacity()['available_bytes'])
        with patch.object(s,'_request',return_value=b'{"storageQuota":{"limit":"1","usage":"2"}}'):
            self.assertEqual(s.storage_capacity()['available_bytes'],0)
        with patch.object(s,'_request',return_value=b'{"storageQuota":{"usage":"UNKNOWN"}}'):
            with self.assertRaisesRegex(ValueError,'DRIVE_CAPACITY_UNKNOWN'):s.storage_capacity()
        for invalid in (b'[]',b'{"storageQuota":[]}',b'{}'):
            with patch.object(s,"_request",return_value=invalid):
                with self.assertRaisesRegex(ValueError,"DRIVE_CAPACITY_UNKNOWN"):s.storage_capacity()
    def test_daily_quota_metric_private_failure_does_not_block(self):
        from tests.test_hybrid_personal_daily import PersonalDaily
        from src.research_simplified import hybrid_personal_daily as d,hybrid_simple_backup as b
        h=PersonalDaily();h.setUp();self.addCleanup(h.doCleanups)
        def unavailable():raise OSError('unavailable')
        h.store.storage_capacity=unavailable
        r=d.run(h.root/'first',h.store,lambda:None,now=h.now,allow_new=True,capture=h.capture,scan=h.scan,archive_report=lambda o,r:list(o.iterdir()))
        self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE')
        self.assertEqual(r['runtime_measurements']['drive_storage_capacity'],{'status':'DRIVE_STORAGE_CAPACITY_UNKNOWN'})
        _,m=b.latest(h.store,d.DATA);name=next(k for k in m['files'] if k.endswith('.run-summary.json'));target=h.root/'summary.json';b.reconstruct(h.store,m,name,target)
        self.assertEqual(json.loads(target.read_bytes())['runtime_measurements'],r['runtime_measurements'])
