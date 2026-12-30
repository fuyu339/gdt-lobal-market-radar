"""Actual bounded collector with deterministic synthetic transport, not real prices."""
import json,sqlite3,unittest
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from src.collectors import hybrid_twelve_owner as owner,hybrid_twelve_current as intake
from tests.test_hybrid_personal_batch import Fake

class HistoryGap(unittest.TestCase):
    def test_closed_unattempted_gap_only_and_no_replay(self):
        with TemporaryDirectory() as td:
            root=Path(td);f=Fake()
            with closing(owner._open_database(root,False)) as db,db:
                # Known prior request (unknown outcome) must never be replayed.
                db.execute('INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?,?)',('unknown','G18','D1',intake.MINIMUM['D1'],'2026-12-21','a','x','y','ATTEMPTED'))
                # A completed request to 22 and 24–25 leaves only 23 unattempted.
                for sid,lo,hi in [('left','2026-12-22','2026-12-22'),('right','2026-12-24','2026-12-25')]:
                    p=intake.plan('G18','D1',lo,hi,now=f.t);raw,t=f.send('/time_series',p['request'],'SYNTHETIC_FIXTURE_ONLY')
                    r,rows,bad=intake.validate_response(raw,p,t)
                    db.execute('INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?,?)',(sid,'G18','D1',lo,hi,p['plan_sha256'],t.isoformat(),'y','CAPTURED'))
                    db.execute('INSERT INTO captures VALUES(?,?,?)',(sid,json.dumps(r),raw))
                    db.executemany('INSERT INTO rows VALUES(?,?,?,?,?,?)',[(sid,*x) for x in rows])
            f.calls=[]
            r=f.run(td,assets=('G18',),history_backfill=True)
            self.assertEqual(r['status'],'PERSONAL_CAPTURE_COMPLETE')
            self.assertEqual([(q['start_date'],q['end_date'])for _,route,q in f.calls if route=='/time_series'],[('2026-12-23','2026-12-23')])
            self.assertEqual(r['actual_requests'],2)
            f.calls=[]
            self.assertEqual(f.run(td,assets=('G18',),history_backfill=True)['status'],'HISTORY_NO_UNATTEMPTED_GAP')
            self.assertEqual(f.calls,[])
            with closing(sqlite3.connect(root/'current-product.sqlite')) as db:
                self.assertEqual(db.execute("SELECT status FROM attempts WHERE scope_id='unknown'").fetchone()[0],'ATTEMPTED')
                self.assertEqual(db.execute("SELECT count(*) FROM rows WHERE source_label='2026-12-23'").fetchone()[0],1)
    def test_h4_during_dst_uses_exact_sydney_nominal_phase(self):
        from datetime import datetime,timezone
        from src.collectors.hybrid_personal_history_gap import gap_plans
        stamp=datetime(2026,12,30,12,tzinfo=timezone.utc)
        # After Sydney's October DST jump, 03:00 wall is 16:00 previous UTC day.
        missing='2026-10-04 16:00:00'
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE attempts(asset,period,lower_label,upper_label)')
            db.executemany('INSERT INTO attempts VALUES(?,?,?,?)',[('G18','H4',intake.MINIMUM['H4'],'2026-10-04 15:59:59'),('G18','H4','2026-10-04 16:00:01','2026-10-05 12:00:00')])
            plans=list(gap_plans(db,('G18',),{('G18','H4'):'2026-10-05 12:00:00'},stamp))
        self.assertEqual([(p['request']['start_date'],p['request']['end_date'])for p in plans],[(missing,missing)])
    def test_post_report_actual_gap_collection_backup_without_scan_repeat(self):
        from unittest.mock import patch
        from src.collectors import hybrid_personal_collector as c
        from src.research_simplified import hybrid_personal_daily as daily,hybrid_simple_backup as b
        from tests.test_hybrid_personal_daily import PersonalDaily
        from tests.test_hybrid_personal_metadata_expansion import MetaFake
        h=PersonalDaily();h.setUp();self.addCleanup(h.doCleanups);state=b.private(h.root/'first');data=b.private(state/'data')
        class WithMeta(MetaFake):
            def send(self,path,params,key):
                return Fake.send(self,path,params,key) if path=='/time_series' else super().send(path,params,key)
        f=WithMeta();f.t=f.t.replace(hour=1,minute=3)
        with closing(owner._open_database(data,False)) as db,db:
            db.execute('INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?,?)',('unknown','G18','D1',intake.MINIMUM['D1'],'2026-12-21','a','x','y','ATTEMPTED'))
            for sid,lo,hi in [('left','2026-12-22','2026-12-22'),('right','2026-12-24','2026-12-25')]:
                p=intake.plan('G18','D1',lo,hi,now=f.t);raw,t=f.send('/time_series',p['request'],'SYNTHETIC_FIXTURE_ONLY')
                r,rows,bad=intake.validate_response(raw,p,t)
                db.execute('INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?,?)',(sid,'G18','D1',lo,hi,p['plan_sha256'],t.isoformat(),'y','CAPTURED'))
                db.execute('INSERT INTO captures VALUES(?,?,?)',(sid,json.dumps(r),raw))
                db.executemany('INSERT INTO rows VALUES(?,?,?,?,?,?)',[(sid,*x) for x in rows])
        with closing(sqlite3.connect(data/daily.EXTRA[0])) as q:q.execute('CREATE TABLE debits(id INTEGER PRIMARY KEY,start_utc TEXT NOT NULL,kind TEXT NOT NULL,outcome TEXT NOT NULL)')
        (data/daily.EXTRA[0]).chmod(0o600)
        with closing(daily._day_db(data)):pass
        scans=[]
        def scan(*args):scans.append(1);return h.scan(*args)
        f.calls=[]
        with patch.object(c,'now',f.now),patch.object(c.time,'sleep',f.wait),patch.object(c,'_send',f.send):
            r=daily.run(state,h.store,lambda:'SYNTHETIC_FIXTURE_ONLY',now=f.t,capture=c.collect_batches,scan=scan,archive_report=lambda o,r:list(o.iterdir()),assets=('G18',),enable_registered_expansion=True,advance_registered_expansion=True)
            self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE')
            self.assertEqual(r['after_report_expansion']['stages'][-1]['stage'],'unattempted_history_gap')
            _,before=b.latest(h.store,daily.DATA);n=len(f.calls)
            r2=daily.run(h.root/'second',h.store,lambda:'SYNTHETIC_FIXTURE_ONLY',now=f.t,capture=c.collect_batches,scan=scan,archive_report=lambda o,r:list(o.iterdir()),assets=('G18',),enable_registered_expansion=True,advance_registered_expansion=True)
            self.assertEqual(r2['status'],'ALREADY_COMPLETE_CLOUD_BACKUP');self.assertEqual(len(f.calls),n)
        self.assertEqual(len(scans),1)
        self.assertEqual(b.latest(h.store,daily.DATA)[1],before)
        with closing(sqlite3.connect(h.root/'second'/'data'/daily.DATA)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM rows WHERE source_label='2026-12-23'").fetchone()[0],1)
    def test_more_than_one_bounded_batch_uses_remaining_quota(self):
        from unittest.mock import patch
        from datetime import date
        from src.collectors import hybrid_personal_collector as c
        from src.research_simplified import hybrid_personal_daily as daily,hybrid_simple_backup as b,hybrid_personal_expansion_after_report as ar
        with TemporaryDirectory() as td:
            root=Path(td);state=b.private(root/'state');data=b.private(state/'data');reports=b.private(state/'reports')
            f=Fake();last=date(2026,12,25);start=last-timedelta(days=52)
            with closing(owner._open_database(data,False)) as db,db:
                db.execute('INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?,?)',('prefix','G18','D1',intake.MINIMUM['D1'],(start-timedelta(days=1)).isoformat(),'a','x','y','ATTEMPTED'))
                for i in range(0,52,2):
                    label=(start+timedelta(days=i)).isoformat()
                    db.execute('INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?,?)',(f'unknown{i}','G18','D1',label,label,'a','x','y','ATTEMPTED'))
                p=intake.plan('G18','D1',last.isoformat(),last.isoformat(),now=f.t)
                raw,t=f.send('/time_series',p['request'],'SYNTHETIC_FIXTURE_ONLY');r,rows,bad=intake.validate_response(raw,p,t)
                db.execute('INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?,?)',('last','G18','D1',last.isoformat(),last.isoformat(),p['plan_sha256'],t.isoformat(),'y','CAPTURED'))
                db.execute('INSERT INTO captures VALUES(?,?,?)',('last',json.dumps(r),raw));db.executemany('INSERT INTO rows VALUES(?,?,?,?,?,?)',[('last',*x) for x in rows])
            with closing(sqlite3.connect(data/daily.EXTRA[0])) as q:q.execute('CREATE TABLE debits(id INTEGER PRIMARY KEY,start_utc TEXT NOT NULL,kind TEXT NOT NULL,outcome TEXT NOT NULL)')
            (data/daily.EXTRA[0]).chmod(0o600)
            with closing(daily._day_db(data)):pass
            f.calls=[];report=reports/'report.json';b.write(report,b'{"synthetic":true}')
            stages=[];store=b.LocalStore(root/'remote')
            with patch.object(c,'now',f.now),patch.object(c.time,'sleep',f.wait),patch.object(c,'_send',f.send):
                ar._history_after_report(state,store,data,[report],lambda:'SYNTHETIC_FIXTURE_ONLY',None,c.collect_batches,stages,database=daily.DATA,extra_databases=daily.EXTRA)
            price=[(p['start_date'],p['end_date']) for _,route,p in f.calls if route=='/time_series']
            self.assertEqual(len(stages),2)
            self.assertEqual(len(price),26);self.assertEqual(len(set(price)),26)
            self.assertEqual(set(price),{((start+timedelta(days=i)).isoformat(),(start+timedelta(days=i)).isoformat())for i in range(1,52,2)})
            self.assertEqual(sum(route=='/api_usage'for _,route,_ in f.calls),2)
