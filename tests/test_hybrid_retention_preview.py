"""Local synthetic scope only: proves recovery of split roots, no Drive."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json, sqlite3
from unittest import TestCase
from src.research_simplified import hybrid_simple_backup as b
from src.research_simplified import hybrid_retention_preview as p
from src.research_simplified import hybrid_personal_daily as daily
from tests import test_hybrid_phase_segmented_archive_v2 as fixture_module

class TestSplitRetention(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=b.private(Path(temp.name))
        self.state=b.private(self.root/'state')
        data=b.private(self.state/'data')
        self.reports=b.private(self.state/'reports')
        self.store=b.LocalStore(self.root/'remote')
        self.scratch=b.private(self.root/'scratch')
        self.fixture=fixture_module.TestV2();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        for db in p.DBS:
            with closing(sqlite3.connect(data/db)) as c:
                c.execute('CREATE TABLE fixture(x)');c.execute('INSERT INTO fixture VALUES (42)');c.commit()
            (data/db).chmod(0o600)
        self.day='2026-12-31'
        source,pin=self.fixture._private_fixture()
        output=self.reports/'daily'
        source.rename(output)
        self.files=daily.archive_for_backup(output,{'private_report_receipt_sha256':pin})
        summary=self.reports/'daily.run-summary.json'
        b.write(summary,b.canonical({'day':self.day,'status':'PRIVATE_REPORT_READY','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','report':{'private_report_receipt_sha256':pin}}))
        view=self.reports/'daily-daily-view.zh.txt'
        b.write(view,('GDT私人中文日报 '+self.day+'\n完整私人日报回执SHA256：'+pin+'\nfixture\n').encode())
        self.files.extend([summary,view])
        self.original=b.publish(self.state,self.store,p.DBS[0],self.files,extra_databases=p.DBS[1:])['manifest']
    def test_split_restore_and_no_deletion(self):
        before={n:self.store.get(n) for n in self.store.names(b.PREFIX)}
        db,rep=p.stage_preview(self.store,self.original,self.day,scratch=self.scratch)
        self.assertEqual((db,rep),p.stage_preview(self.store,self.original,self.day,scratch=self.scratch))
        a=p.restore_preview(self.store,db,destination=self.root/'db')
        c=p.restore_preview(self.store,rep,destination=self.root/'report')
        self.assertEqual(a['kind'],'db');self.assertEqual(c['kind'],'report')
        self.assertEqual({n:self.store.get(n) for n in before},before)
        plan=p.plan_preview(self.store,as_of=self.day,scratch=self.scratch)
        self.assertEqual(set(plan['retained_split_roots']),{db,rep});self.assertEqual(plan['delete_candidates'],[])
        self.assertEqual(plan['local_scoped_unique_bytes'],sum(len(self.store.get(n)) for n in self.store.names(b.PREFIX)))
    def test_wrong_date_and_corrupted_chunk_no_roots(self):
        with self.assertRaises(ValueError):p.stage_preview(self.store,self.original,'2026-12-30',scratch=self.scratch)
        self.assertEqual(self.store.names(p.ROOT),[])
        name=self.store.names(b.PREFIX+'chunk-')[0]
        f=self.store.root/name;raw=f.read_bytes();f.write_bytes(bytes([raw[0]^1])+raw[1:])
        with self.assertRaises(ValueError):p.stage_preview(self.store,self.original,self.day,scratch=self.scratch)
        self.assertEqual(self.store.names(p.ROOT),[])
    def stage_day(self, day):
        summary=next(x for x in self.files if x.name.endswith('.run-summary.json'))
        view=next(x for x in self.files if x.name.endswith('-daily-view.zh.txt'))
        d=json.loads(summary.read_bytes())
        summary.write_bytes(b.canonical(dict(d,day=day)))
        view.write_bytes(('GDT私人中文日报 '+day+'\n完整私人日报回执SHA256：'+d['report']['private_report_receipt_sha256']+'\nfixture\n').encode())
        source=b.publish(self.state,self.store,p.DBS[0],self.files,extra_databases=p.DBS[1:])['manifest']
        return p.stage_preview(self.store,source,day,scratch=self.scratch)
    def test_calendar_and_db_day_selection(self):
        before={day:self.stage_day(day) for day in
                ('2015-12-31','2020-12-30','2026-11-24','2026-12-15',
                 '2026-12-24','2026-12-25','2026-12-26','2026-12-27',
                 '2026-12-28','2026-12-29','2026-12-30','2026-12-31')}
        plan=p.plan_preview(self.store,as_of=self.day,scratch=self.scratch)
        kept=set(plan['retained_split_roots'])
        self.assertNotIn(before['2015-12-31'][1],kept)
        self.assertIn(before['2020-12-30'][1],kept)
        self.assertNotIn(before['2026-12-24'][0],kept)
        self.assertIn(before['2026-12-25'][0],kept)
        self.assertIn(before['2026-11-24'][1],kept)
        self.assertEqual(plan['delete_candidates'],[])
        self.assertTrue(set(self.store.names(b.PREFIX+'manifest-')))
    def test_no_real_drive(self):
        with self.assertRaisesRegex(ValueError,'LOCAL_FIXTURE_ONLY'):
            p.stage_preview(object(),self.original,self.day,scratch=self.scratch)
