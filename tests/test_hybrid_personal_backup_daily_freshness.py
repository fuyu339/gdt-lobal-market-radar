"""The hourly LaunchAgent may run before the day's cloud report is ready."""
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import json,sqlite3,unittest
from unittest.mock import patch
from src.research_simplified import hybrid_simple_backup as b

class DailyFreshness(unittest.TestCase):
    def setUp(self):
        self.t=TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name);self.cloud=b.private(self.root/'cloud')
        self.mac=b.private(self.root/'mac');self.store=b.LocalStore(self.root/'store')
        self.data=b.private(self.cloud/'data');self.reports=b.private(self.cloud/'reports')
        self.db='current-product.sqlite'
        with closing(sqlite3.connect(self.data/self.db)) as con:
            con.execute('create table sample(n int)');con.execute('insert into sample values (1)');con.commit()
        (self.data/self.db).chmod(0o600)
    def publish(self,stamp,day,report_ready=True):
        s=self.reports/(stamp+'.run-summary.json')
        b.write(s,b.canonical({'day':day,'status':'PRIVATE_REPORT_READY' if report_ready else 'PRIVATE_DATA_ONLY','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}))
        with patch.object(b,'datetime',wraps=datetime) as clock:
            clock.now.return_value=datetime.strptime(stamp,'%Y%m%dT%H%M%S%fZ').replace(tzinfo=timezone.utc)
            b.publish(self.cloud,self.store,self.db,[s])
    def marker(self):
        return self.mac/'backups'/'day-2026-12-31-current-product.sqlite.json'
    @patch.object(b,'day',return_value='2026-12-31')
    def test_early_backup_then_new_report_same_calendar_day(self,_):
        self.publish('20261229T214500000000Z','2026-12-30')
        self.assertEqual(b.pull(self.mac,self.store,self.db)['status'],'MAC_DAILY_BACKUP_OK')
        first=self.marker().read_bytes()
        self.assertEqual(b.pull(self.mac,self.store,self.db)['status'],'MAC_BACKUP_AWAITING_CURRENT_REPORT')
        self.assertEqual(self.marker().read_bytes(),first)
        self.publish('20261230T214500000000Z','2026-12-31')
        self.assertEqual(b.pull(self.mac,self.store,self.db)['status'],'MAC_DAILY_BACKUP_OK')
        self.assertNotEqual(self.marker().read_bytes(),first)
        self.assertEqual(len(list((self.mac/'backups').glob('snapshot-*'))),2)
        with patch.object(b,'reconstruct',side_effect=AssertionError('unchanged generation must not download data again')):
            self.assertEqual(b.pull(self.mac,self.store,self.db)['status'],'ALREADY_BACKED_UP_TODAY')
    @patch.object(b,'day',return_value='2026-12-31')
    def test_same_day_ready_report_newer_data_generation_is_backed_up(self,_):
        self.publish('20261230T214000000000Z','2026-12-31')
        self.assertEqual(b.pull(self.mac,self.store,self.db)['status'],'MAC_DAILY_BACKUP_OK')
        old=self.marker().read_bytes();oldmeta=json.loads(old)
        # Ordinary same-day post-report expansion updates only database,
        # preserving the actual report file and logical date.
        with closing(sqlite3.connect(self.data/self.db)) as db:
            db.execute('INSERT INTO sample VALUES (2)');db.commit()
        report=self.reports/'20261230T214000000000Z.run-summary.json'
        with patch.object(b,'datetime',wraps=datetime) as clock:
            clock.now.return_value=datetime.strptime('20261230T221000000000Z','%Y%m%dT%H%M%S%fZ').replace(tzinfo=timezone.utc)
            b.publish(self.cloud,self.store,self.db,[report])
        with patch.object(b,'reconstruct',wraps=b.reconstruct) as read_remote:
            self.assertEqual(b.pull(self.mac,self.store,self.db)['status'],'MAC_DAILY_BACKUP_OK')
            self.assertEqual([call.args[2] for call in read_remote.call_args_list],[self.db])
        new=json.loads(self.marker().read_bytes());self.assertNotEqual(new['manifest'],oldmeta['manifest'])
        self.assertEqual(new['hashes'][report.name],oldmeta['hashes'][report.name])
        with closing(sqlite3.connect(self.mac/'backups'/new['directory']/self.db)) as c:self.assertEqual(c.execute('SELECT n FROM sample ORDER BY n').fetchall(),[(1,),(2,)])
        with patch.object(b,'reconstruct',side_effect=AssertionError('same generation re-download')):
            self.assertEqual(b.pull(self.mac,self.store,self.db)['status'],'ALREADY_BACKED_UP_TODAY')
        with patch.object(self.store,'names',side_effect=ValueError('DRIVE_UNAVAILABLE_NOT_CORRUPT')):
            with self.assertRaisesRegex(ValueError,'UNAVAILABLE'):b.pull(self.mac,self.store,self.db)
        self.assertEqual(json.loads(self.marker().read_bytes()),new)
        self.assertEqual(len(list((self.mac/'backups'/'day-marker-history').glob('*.json'))),1)

    @patch.object(b,'day',return_value='2026-12-31')
    def test_partial_then_ready_and_unknown_transport_preserves_previous(self,_):
        self.publish('20261230T213500000000Z','2026-12-31',False)
        self.assertEqual(b.pull(self.mac,self.store,self.db)['status'],'MAC_DAILY_BACKUP_OK')
        before=self.marker().read_bytes()
        with patch.object(self.store,'names',side_effect=ValueError('DRIVE_UNAVAILABLE_NOT_CORRUPT')):
            with self.assertRaisesRegex(ValueError,'UNAVAILABLE'):b.pull(self.mac,self.store,self.db)
        self.assertEqual(self.marker().read_bytes(),before)
        self.publish('20261230T215000000000Z','2026-12-31')
        self.assertEqual(b.pull(self.mac,self.store,self.db)['status'],'MAC_DAILY_BACKUP_OK')
        self.assertEqual(b.pull(self.mac,self.store,self.db)['status'],'ALREADY_BACKED_UP_TODAY')
    @patch.object(b,'day',return_value='2026-12-31')
    def test_interruption_before_replace_and_stale_listing(self,_):
        self.publish('20261230T213000000000Z','2026-12-31',False)
        self.assertEqual(b.pull(self.mac,self.store,self.db)['status'],'MAC_DAILY_BACKUP_OK')
        original=self.marker().read_bytes()
        self.publish('20261230T214000000000Z','2026-12-31')
        with patch.object(b.os,'replace',side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):b.pull(self.mac,self.store,self.db)
        self.assertEqual(self.marker().read_bytes(),original)
        self.assertEqual(b.pull(self.mac,self.store,self.db)['status'],'MAC_DAILY_BACKUP_OK')
        self.assertEqual(len(list((self.mac/'backups'/'day-marker-history').glob('*.json'))),1)
        # A future day can use this snapshot but never regress its pointer.
        with patch.object(b,'day',return_value='2027-01-01'):
            self.assertEqual(b.pull(self.mac,self.store,self.db)['status'],'MAC_DAILY_BACKUP_OK')
            marker=self.mac/'backups'/'day-2027-01-01-current-product.sqlite.json'
            current=marker.read_bytes()
            old=next(n for n in self.store.names(b.PREFIX+'manifest-') if '213000' in n)
            with patch.object(self.store,'names',return_value=[old]):
                with self.assertRaisesRegex(ValueError,'CLOUD_GENERATION_REGRESSED'):b.pull(self.mac,self.store,self.db)
            self.assertEqual(marker.read_bytes(),current)
if __name__=='__main__':unittest.main()
