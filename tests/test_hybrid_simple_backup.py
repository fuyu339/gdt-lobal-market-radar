import os,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from src.research_simplified import hybrid_simple_backup as b
class SimpleBackup(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name)
        self.cloud=b.private(self.root/'cloud');b.private(self.cloud/'data');b.private(self.cloud/'reports')
        self.mac=b.private(self.root/'mac');self.store=b.LocalStore(self.root/'store')
        for name in ('current.sqlite','quota.sqlite'):
            p=self.cloud/'data'/name
            with sqlite3.connect(p) as db:db.execute('CREATE TABLE x(v)');db.execute('INSERT INTO x VALUES(42)')
            p.chmod(0o600)
        self.report=self.cloud/'reports'/'report.html';self.report.write_bytes(b'x'*(b.CHUNK+100));self.report.chmod(0o600)
    def test_publish_pull_hydrate(self):
        r=b.publish(self.cloud,self.store,'current.sqlite',[self.report],['quota.sqlite'])
        self.assertEqual(r['status'],'PRIVATE_BACKUP_OK');self.assertEqual(r['files'],3)
        self.assertEqual(b.pull(self.mac,self.store,'current.sqlite')['status'],'MAC_DAILY_BACKUP_OK')
        self.assertEqual(b.pull(self.mac,self.store,'current.sqlite')['status'],'ALREADY_BACKED_UP_TODAY')
        fresh=b.private(self.root/'fresh')
        self.assertEqual(b.hydrate(fresh,self.store,'current.sqlite')['status'],'CLOUD_HYDRATE_OK')
        for n in ('current.sqlite','quota.sqlite'):
            with sqlite3.connect(fresh/'data'/n) as db:self.assertEqual(db.execute('select v from x').fetchone(),(42,))
        self.assertEqual(b.hydrate(fresh,self.store,'current.sqlite')['status'],'EXISTING_DB_VALID')
        self.assertEqual((next((self.mac/'backups').glob('snapshot-*'))/'report.html').stat().st_size,b.CHUNK+100)
    def test_corruption_does_not_promote(self):
        b.publish(self.cloud,self.store,'current.sqlite')
        _,m=b.latest(self.store,'current.sqlite')
        k=m['files']['current.sqlite']['segments'][0][0]
        (self.store.root/(b.PREFIX+'chunk-'+k)).write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError,'BACKUP_CHUNK_CORRUPT'):b.pull(self.mac,self.store,'current.sqlite')
        self.assertEqual(list((self.mac/'backups').glob('day-*')),[])
        fresh=b.private(self.root/'fresh')
        with self.assertRaisesRegex(ValueError,'BACKUP_CHUNK_CORRUPT'):b.hydrate(fresh,self.store,'current.sqlite')
        self.assertFalse((fresh/'data'/'current.sqlite').exists())
    def test_locks_and_unavailable_not_missing(self):
        with b.locked(self.cloud):
            with self.assertRaises(BlockingIOError):b.publish(self.cloud,self.store,'current.sqlite')
        fresh=b.private(self.root/'fresh')
        with patch.object(self.store,'names',side_effect=ValueError('DRIVE_UNAVAILABLE_NOT_CORRUPT')):
            with self.assertRaisesRegex(ValueError,'UNAVAILABLE'):b.hydrate(fresh,self.store,'current.sqlite')
        self.assertEqual(b.hydrate(fresh,self.store,'current.sqlite')['status'],'NO_BACKUP_NEW_DATABASE')
    def test_recover_corrupt_and_valid_no_overwrite(self):
        b.publish(self.cloud,self.store,'current.sqlite')
        dest=self.cloud/'data'/'current.sqlite'
        with sqlite3.connect(dest) as db:db.execute('UPDATE x SET v=43')
        self.assertEqual(b.recover(self.cloud,self.store,'current.sqlite')['status'],'VALID_CLOUD_DATA_NOT_OVERWRITTEN')
        with sqlite3.connect(dest) as db:self.assertEqual(db.execute('select v from x').fetchone(),(43,))
        dest.write_bytes(b'corrupt data')
        self.assertEqual(b.recover(self.cloud,self.store,'current.sqlite')['status'],'CLOUD_CORRUPTION_RESTORED')
        self.assertTrue(list((self.cloud/'quarantine').glob('*')))
        with sqlite3.connect(dest) as db:self.assertEqual(db.execute('select v from x').fetchone(),(42,))
    def test_required_quota_partial_or_absent_rejected(self):
        b.publish(self.cloud,self.store,'current.sqlite')
        fresh=b.private(self.root/'fresh')
        with self.assertRaisesRegex(ValueError,'REQUIRED_BACKUP_DATABASE_MISSING'):b.hydrate(fresh,self.store,'current.sqlite',['quota.sqlite'])
        with sqlite3.connect(fresh/'data'/'quota.sqlite') as db:db.execute('CREATE TABLE x(v)')
        (fresh/'data'/'quota.sqlite').chmod(0o600)
        with self.assertRaisesRegex(ValueError,'RESTORE_MIXED_GENERATION'):b.hydrate(fresh,self.store,'current.sqlite',['quota.sqlite'])
