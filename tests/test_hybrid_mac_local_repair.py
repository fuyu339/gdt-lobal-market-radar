"""Actual local SQLite backup-repair entry point, synthetic store only."""
from tests.test_hybrid_personal_recovery_entry import RecoveryEntry
from src.research_simplified import hybrid_simple_backup as b,hybrid_simple_mac_recovery as r,hybrid_personal_daily as d
from unittest.mock import patch
import json,unittest

class LocalRepair(unittest.TestCase):
    def setUp(self):
        self.f=RecoveryEntry();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.backups=self.f.mac/'backups'
        self.marker=next(self.backups.glob('day-*'))
        self.original=json.loads(self.marker.read_bytes())
        self.target=self.backups/self.original['directory']
        self.bad=self.target/d.DATA
    def check_repaired(self):
        self.assertEqual(b.digest(self.bad),self.original['hashes'][d.DATA])
        self.assertTrue(b.integrity(self.bad))
        self.assertEqual(len(list((self.backups/'quarantine').rglob(d.DATA))),1)
        self.assertEqual(next((self.backups/'quarantine').rglob(d.DATA)).read_bytes(),b'bad')
        self.assertEqual(self.f.dispatches,0)
    def assist(self,day):
        with patch.object(b,'day',return_value=day):
            return r.mac_backup_or_assist(self.f.mac,self.f.store,d.DATA,d.EXTRA,
                     no_active_job=lambda:True,dispatch=self.f.callback)
    def test_same_day_damaged_local_generation_repaired_no_dispatch_idempotent(self):
        self.bad.write_bytes(b'bad')
        self.assertEqual(self.assist('2026-12-29')['status'],'MAC_DAILY_BACKUP_OK')
        self.check_repaired()
        self.assertEqual(self.assist('2026-12-29')['status'],'ALREADY_BACKED_UP_TODAY')
    def test_prior_day_damaged_same_generation_repaired_no_dispatch(self):
        self.bad.write_bytes(b'bad')
        self.assertEqual(self.assist('2026-12-30')['status'],'MAC_DAILY_BACKUP_OK')
        self.check_repaired()
        self.assertEqual(self.assist('2026-12-30')['status'],'ALREADY_BACKED_UP_TODAY')
    def test_newer_verified_cloud_generation_wins(self):
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(self.f.cloud/'data'/d.DATA)) as db:
            db.execute('INSERT INTO fixture VALUES(99)');db.commit()
        b.publish(self.f.cloud,self.f.store,d.DATA,extra_databases=d.EXTRA)
        latest,m=b.latest(self.f.store,d.DATA)
        self.bad.write_bytes(b'bad')
        with patch.object(self.f.store,'put',side_effect=AssertionError('unexpected recovery write')):
            self.assertEqual(self.assist('2026-12-29')['status'],'MAC_DAILY_BACKUP_OK')
        now=json.loads(self.marker.read_bytes())
        self.assertEqual(now['manifest'],latest)
        self.assertEqual(now['hashes'][d.DATA],m['files'][d.DATA]['sha256'])
        self.assertEqual(self.bad.read_bytes(),b'bad')
        self.assertTrue(b.integrity(self.backups/now['directory']/d.DATA))
        self.assertEqual(self.f.dispatches,0)
    def test_unavailable_cloud_preserves_local_marker_and_corrupt_bytes(self):
        self.bad.write_bytes(b'bad')
        marker=self.marker.read_bytes()
        with patch.object(self.f.store,'names',side_effect=ValueError('DRIVE_UNAVAILABLE_NOT_CORRUPT')):
            with self.assertRaisesRegex(ValueError,'UNAVAILABLE'):self.assist('2026-12-29')
        self.assertEqual(self.marker.read_bytes(),marker)
        self.assertEqual(self.bad.read_bytes(),b'bad')
        self.assertFalse((self.backups/'quarantine').exists())
        self.assertEqual(self.f.dispatches,0)
    def test_unpinned_local_conflict_not_moved(self):
        self.bad.write_bytes(b'bad')
        self.marker.unlink()
        with patch.object(b,'day',return_value='2026-12-30'):
            with self.assertRaisesRegex(ValueError,'EXISTING_LOCAL_CONFLICT'):
                b.pull(self.f.mac,self.f.store,d.DATA)
        self.assertEqual(self.bad.read_bytes(),b'bad')
        self.assertFalse((self.backups/'quarantine').exists())
