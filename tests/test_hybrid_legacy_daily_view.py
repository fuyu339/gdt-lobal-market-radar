"""Old complete V2 synthetic archive compatibility and only-small retry."""
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from contextlib import closing
from unittest import TestCase
from unittest.mock import patch
import os,sqlite3
from tests import test_hybrid_phase_archive as fixture_module
from src.research_simplified import hybrid_simple_backup as b,hybrid_phase_segmented_archive_v2 as seg
from src.research_simplified import hybrid_legacy_daily_view as v

class LegacyDailyView(TestCase):
    def setUp(self):
        self.fixture=fixture_module.TestPhaseArchive();self.fixture.setUp();self.addCleanup(self.fixture.tearDown)
        self.root=self.fixture.root
        self.day=datetime.fromisoformat(self.fixture.report['generated_at_utc']).astimezone(ZoneInfo('Australia/Adelaide')).date().isoformat()
        self.store=b.LocalStore(self.root/'remote-fixture')
        for name in v.DBS:
            p=self.fixture.data/name;os.close(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600))
            with closing(sqlite3.connect(p))as c:c.execute('CREATE TABLE t (x INTEGER)');c.commit()
        dest=self.fixture.reports/'old-v2';result=seg.archive(self.fixture.path,dest,source_receipt_sha256=self.fixture.pin,synthetic=True)
        base=self.day+'-old-ba0-fixture';pin=self.fixture.reports/(base+'-v2-pin.json')
        b.write(pin,b.canonical({'schema':'GDT_PERSONAL_DAILY_V2_BACKUP_PIN','manifest_sha256':result['manifest_sha256'],
                  'source_receipt_sha256':self.fixture.pin,'segment_count':result['segment_count']}))
        summary=self.fixture.reports/(base+'.run-summary.json')
        # ba0 never recorded analysis_cutoff_utc. Exact original generated_at
        # must be preserved as generation clock, not invented analysis clock.
        b.write(summary,b.canonical({'day':self.day,'status':'PRIVATE_REPORT_READY','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
               'report':{'status':'PRIVATE_PERSONAL_REPORT_WRITTEN','private_report_receipt_sha256':self.fixture.pin}}))
        b.publish(self.root,self.store,v.DATA,[*sorted(dest.iterdir()),pin,summary],extra_databases=v.DBS[1:])
        self.name,self.manifest=b.latest(self.store,v.DATA)
    def test_actual_original_v2_verification_then_retry_small_only(self):
        before=self.store.get(self.name)
        with patch.object(self.store,'put_text',side_effect=OSError('synthetic interrupted direct write')):
            with self.assertRaises(OSError):
                v.publish_legacy_same_day_view(self.store,self.name,self.manifest,self.day,synthetic=True)
        self.assertTrue(self.store.names(v._receipt_name(self.day,True)))
        # Any attempted second archive verification/reconstruction of V2 is
        # a fail. Retry must use just the immutable small supplement and pin.
        with patch.object(seg,'verify',side_effect=AssertionError('large report repeated')),patch.object(v,'_build_supplement',side_effect=AssertionError('recomputed old view')):
            got=v.publish_legacy_same_day_view(self.store,self.name,self.manifest,self.day,synthetic=True)
        self.assertEqual(got['status'],'SYNTHETIC_LEGACY_DAILY_VIEW_ONLY')
        raw=self.store.get(got['name']).decode()
        self.assertIn(v.MARKER,raw)
        self.assertIn('原日报生成时点（旧版独立分析时点未记录）',raw)
        self.assertIn('B榜 TOP10',raw)
        self.assertIn('A榜保持UNKNOWN',raw)
        self.assertEqual(b.latest(self.store,v.DATA)[0],self.name)
        self.assertEqual(self.store.get(self.name),before)
        self.assertEqual(self.store.names(b.PREFIX+'daily-view-'),[])
    def test_corrupt_original_segment_cannot_create_supplement(self):
        spec=self.manifest['files']['0001.seg'];key=b.PREFIX+'chunk-'+spec['segments'][0][0]
        path=self.store.root/key;raw=path.read_bytes();path.write_bytes(b'X'+raw[1:])
        with self.assertRaises(ValueError):
            v.publish_legacy_same_day_view(self.store,self.name,self.manifest,self.day,synthetic=True)
        self.assertEqual(self.store.names(v._receipt_name(self.day,True)),[])
        self.assertEqual(self.store.names(b.PREFIX+'fixture-daily-view-'),[])
    def test_existing_unbound_visible_file_never_overwritten(self):
        name=b.PREFIX+'fixture-daily-view-'+self.day+'.zh.txt'
        self.store.put_text(name,b'unbound fixture bytes')
        with patch.object(seg,'verify',side_effect=AssertionError('unnecessary old archive read')):
            got=v.publish_legacy_same_day_view(self.store,self.name,self.manifest,self.day,synthetic=True)
        self.assertEqual(got['status'],'PRIVATE_LEGACY_DAILY_VIEW_EXISTING_UNVERIFIED_BACKUP_PRESERVED')
        self.assertEqual(self.store.get(name),b'unbound fixture bytes')
    def test_new_report_with_missing_view_is_not_mislabeled_legacy(self):
        import json
        key=next(k for k in self.manifest['files'] if k.endswith('.run-summary.json'))
        path=self.fixture.reports/key
        obj=json.loads(path.read_bytes());obj['daily_view']={'status':'PRIVATE_VIEW_NOT_PREPARED'}
        path.unlink();b.write(path,b.canonical(obj))
        pin=self.fixture.reports/next(k for k in self.manifest['files'] if k.endswith('-v2-pin.json'))
        dest=self.fixture.reports/'old-v2'
        b.publish(self.root,self.store,v.DATA,[*sorted(dest.iterdir()),pin,path],extra_databases=v.DBS[1:])
        name,manifest=b.latest(self.store,v.DATA)
        with patch.object(seg,'verify',side_effect=AssertionError('new report cannot become legacy')):
            with self.assertRaisesRegex(ValueError,'NEW_REPORT_MISSING_COMPACT_VIEW_NOT_LEGACY'):
                v.publish_legacy_same_day_view(self.store,name,manifest,self.day,synthetic=True)
        self.assertEqual(self.store.names(v._receipt_name(self.day,True)),[])
