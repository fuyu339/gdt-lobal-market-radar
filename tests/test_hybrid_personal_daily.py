from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import os,sqlite3,unittest
from unittest.mock import patch
from src.research_simplified import hybrid_personal_daily as d
from src.research_simplified import hybrid_simple_backup as b

class PersonalDaily(unittest.TestCase):
    def setUp(self):
        self.t=TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name);self.store=b.LocalStore(self.root/'remote-fixture')
        self.now=datetime(2026,12,29,22,tzinfo=timezone.utc);self.calls=0
    def capture(self,root,**kwargs):
        self.calls+=1
        for name in (d.DATA,d.EXTRA[0]):
            p=root/name
            if not p.exists():os.close(os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600))
            with closing(sqlite3.connect(p)) as c:
                c.execute('CREATE TABLE IF NOT EXISTS fixture (x INTEGER)')
                c.execute('INSERT INTO fixture VALUES (1)');c.commit()
        return {'status':'SYNTHETIC_ONLY','actual_requests':0,'confirmed_http_200':0,'db_integrity':'ok'}
    def scan(self,root,assets,output):
        output.mkdir(mode=0o700)
        p=output/'fixture.json'
        with os.fdopen(os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'wb') as f:f.write(b'{}')
        return {'status':'PRIVATE_PERSONAL_REPORT_WRITTEN','total_candidates':0}
    def test_init_requires_consent_and_success_hydrates_skip(self):
        with self.assertRaisesRegex(ValueError,'INITIAL_STATE_REQUIRES_EXPLICIT_SEED'):
            d.run(self.root/'first',self.store,lambda:None,now=self.now,capture=self.capture,scan=self.scan,archive_report=lambda o,r:list(o.iterdir()))
        self.assertEqual(self.calls,0)
        r=d.run(self.root/'first',self.store,lambda:None,now=self.now,allow_new=True,capture=self.capture,scan=self.scan,archive_report=lambda o,r:list(o.iterdir()))
        self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE')
        q=d.run(self.root/'second',self.store,lambda:None,now=self.now,capture=self.capture,scan=self.scan,archive_report=lambda o,r:list(o.iterdir()))
        self.assertEqual(q['status'],'ALREADY_COMPLETE_CLOUD_BACKUP');self.assertEqual(self.calls,1)
        for k in (d.DATA,*d.EXTRA):self.assertTrue((self.root/'second'/'data'/k).is_file())
    def test_failed_scan_preserves_data_quota(self):
        def fail(*args):raise ValueError('FIXTURE_SCAN_FAIL')
        r=d.run(self.root/'first',self.store,lambda:None,now=self.now,allow_new=True,capture=self.capture,scan=fail)
        self.assertEqual(r['status'],'PRIVATE_DATA_SAVED_REPORT_NOT_RUN')
        self.assertEqual(self.calls,1)
        self.assertIsNotNone(b.latest(self.store,d.DATA))
    def test_adelaide_two_seasons(self):
        summer=datetime(2026,12,29,21,35,tzinfo=timezone.utc)
        winter=datetime(2026,6,30,22,35,tzinfo=timezone.utc)
        self.assertTrue(d.schedule_eligible(summer,'30 21 * * *'))
        self.assertFalse(d.schedule_eligible(summer,'30 22 * * *'))
        self.assertTrue(d.schedule_eligible(winter,'30 22 * * *'))
        self.assertFalse(d.schedule_eligible(winter,'30 21 * * *'))
