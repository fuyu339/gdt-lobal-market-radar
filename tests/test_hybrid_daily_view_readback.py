"""Focused private readback receipt tests; no actual market or remote store."""
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json,os,sqlite3

from src.research_simplified import hybrid_simple_backup as b
from src.research_simplified import hybrid_private_daily_view as view
from src.research_simplified import hybrid_legacy_daily_view as legacy

class DailyViewReadback(TestCase):
    day='2026-12-31'
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name);self.state=b.private(root/'state')
        self.data=b.private(self.state/'data');self.reports=b.private(self.state/'reports')
        self.store=b.LocalStore(root/'remote')
        self.raw=(view.FIXTURE_MARK+' '+self.day+'\nfixture only\n').encode()
        self.receipt=b.PREFIX+'fixture-daily-view-'+self.day+'-readback.json'
        for name in legacy.DBS:
            p=self.data/name;os.close(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600))
            with closing(sqlite3.connect(p))as c:c.execute('CREATE TABLE t(x)');c.commit()
    def commit(self,files):
        b.publish(self.state,self.store,legacy.DATA,files,extra_databases=legacy.DBS[1:])
        return b.latest(self.store,legacy.DATA)
    def test_receipt_interruption_new_manifest_reuses_original_binding_conflict_preserved(self):
        p=self.reports/(self.day+'-fixture'+view.SUFFIX);b.write(p,self.raw)
        name,m=self.commit([p]);put=self.store.put
        def fail_receipt(key,raw):
            if key==self.receipt:raise OSError('fixture readback receipt interrupted')
            return put(key,raw)
        with patch.object(self.store,'put',side_effect=fail_receipt):
            result=view.publish_committed_view(self.store,m,self.day,synthetic=True)
        self.assertEqual(result['status'],'SYNTHETIC_DAILY_VIEW_ONLY')
        self.assertEqual(result['readback_receipt_status'],'PRIVATE_VIEW_READBACK_RECEIPT_UNAVAILABLE')
        self.assertEqual(self.store.get(result['name']),self.raw)
        self.assertEqual(self.store.names(self.receipt),[])
        result=view.publish_committed_view(self.store,m,self.day,synthetic=True)
        self.assertEqual(result['readback_receipt_status'],'PRIVATE_VIEW_READBACK_RECEIPT_READY')
        saved=self.store.get(self.receipt);receipt=json.loads(saved)
        self.assertEqual(receipt['source']['name'],name);self.assertEqual(receipt['view_sha256'],b.sha(self.raw))
        datetime.fromisoformat(receipt['first_verified_utc'])
        self.assertEqual(result['readback_receipt_sha256'],b.sha(saved))
        with closing(sqlite3.connect(self.data/legacy.DATA))as c:c.execute('INSERT INTO t VALUES (1)');c.commit()
        later,m2=self.commit([p]);self.assertNotEqual(later,name)
        self.assertEqual(view.publish_committed_view(self.store,m2,self.day,synthetic=True),result)
        self.assertEqual(self.store.get(self.receipt),saved)
        # An independently corrupted date receipt cannot be overwritten.
        conflict=b'{}';(self.store.root/self.receipt).write_bytes(conflict)
        got=view.publish_committed_view(self.store,m2,self.day,synthetic=True)
        self.assertEqual(got['readback_receipt_status'],'PRIVATE_VIEW_READBACK_RECEIPT_UNAVAILABLE')
        self.assertEqual(self.store.get(self.receipt),conflict)
        self.assertEqual(self.store.get(got['name']),self.raw)
    def test_legacy_small_committed_supplement_receipt_only_no_original_archive_replay(self):
        # Existing prior supplement and original manifest/pin produced by
        # earlier archive acceptance. This is a small retry-only fixture.
        self.raw=(view.FIXTURE_MARK+' '+self.day+'\n'+legacy.MARKER+'\nfixture only\n').encode()
        base=self.day+'-fixture';sumf=self.reports/(base+'.run-summary.json');pinf=self.reports/(base+'-v2-pin.json')
        b.write(sumf,b'{}');b.write(pinf,b.canonical({'manifest_sha256':'1'*64,'source_receipt_sha256':'2'*64}))
        name,m=self.commit([sumf,pinf])
        source=legacy._receipt_name(self.day,True)
        payload={'schema':legacy.SCHEMA,'day':self.day,'original_manifest':name,'original_summary_file':sumf.name,
            'original_pin_file':pinf.name,'summary_sha256':m['files'][sumf.name]['sha256'],'pin_sha256':m['files'][pinf.name]['sha256'],
            'v2_manifest_sha256':'1'*64,'source_receipt_sha256':'2'*64,'view_sha256':b.sha(self.raw),'view_bytes':len(self.raw),
            'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
        self.store.put(legacy._chunk_name(payload['view_sha256']),self.raw)
        supplement=b.canonical({**payload,'receipt_sha256':b.sha(b.canonical(payload))})
        self.store.put(source,supplement)
        with patch.object(legacy,'_build_supplement',side_effect=AssertionError('original archive must not replay')):
            got=legacy.publish_legacy_same_day_view(self.store,name,m,self.day,synthetic=True)
            self.assertEqual(got['status'],'SYNTHETIC_LEGACY_DAILY_VIEW_ONLY')
            self.assertEqual(got['readback_receipt_status'],'PRIVATE_VIEW_READBACK_RECEIPT_READY')
            self.assertEqual(legacy.publish_legacy_same_day_view(self.store,name,m,self.day,synthetic=True),got)
        r=json.loads(self.store.get(self.receipt));self.assertEqual(r['source'],{'kind':'LEGACY_VIEW_SUPPLEMENT','name':source,'sha256':b.sha(supplement)})
        self.assertEqual(self.store.get(got['name']),self.raw)
