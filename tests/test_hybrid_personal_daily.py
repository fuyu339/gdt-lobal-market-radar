from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import os,sqlite3,unittest,io,json
from contextlib import redirect_stdout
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

    def test_expanded_private_entry_uses_batch_and_all_approved_assets(self):
        from src.collectors import hybrid_personal_collector as c
        with patch.object(d,'run',return_value={'status':'PRIVATE_DAILY_COMPLETE'}) as runner:
            d.run_expanded(self.root/'first',self.store,lambda:None,allow_new=True)
        self.assertEqual(runner.call_args.kwargs['assets'],c.ALLOWED)
        self.assertEqual(len(runner.call_args.kwargs['assets']),12)
        self.assertIs(runner.call_args.kwargs['capture'],c.collect_batches)
        self.assertTrue(runner.call_args.kwargs['allow_new'])

    def test_public_cli_stdout_excludes_private_aggregate(self):
        value={'status':'PRIVATE_DAILY_COMPLETE','capture':{'actual_requests':5},'report':{'total_candidates':148,'displayed_assets_by_model':{'new':{'global':1}}},'backup':{'manifest':'private-opaque'}}
        out=io.StringIO()
        with patch.object(d.backup,'DriveStore',return_value=None),patch.object(d,'run',return_value=value),redirect_stdout(out):
            rc=d.main(['--state',str(self.root/'first'),'--credentials',str(self.root/'secret'),'--manual'])
        self.assertEqual(rc,0);self.assertEqual(json.loads(out.getvalue()),{'status':'PRIVATE_DAILY_COMPLETE','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'})

    def test_public_cli_failure_excludes_private_error_and_skip_excludes_context(self):
        args=['--state',str(self.root/'first'),'--credentials',str(self.root/'secret'),'--manual']
        out=io.StringIO()
        with patch.object(d.backup,'DriveStore',side_effect=ValueError('PRIVATE_ID_123')),redirect_stdout(out):
            self.assertEqual(d.main(args),3)
        self.assertEqual(json.loads(out.getvalue()),{'status':'BLOCKED','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'})
        out=io.StringIO()
        with patch.object(d,'schedule_eligible',return_value=False),patch.object(d.backup,'DriveStore') as store,redirect_stdout(out):
            self.assertEqual(d.main(args[:-1]),0);store.assert_not_called()
        self.assertEqual(json.loads(out.getvalue()),{'status':'OTHER_SEASON_SKIP','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'})

    def test_expanded_cli_and_hosted_workflow_select_private_only_lane(self):
        out=io.StringIO()
        args=['--state',str(self.root/'first'),'--credentials',str(self.root/'credentials'),'--manual','--expanded-private']
        with patch.object(d.backup,'DriveStore',return_value=None),patch.object(d,'run_expanded',return_value={'status':'PRIVATE_DAILY_COMPLETE','report':{'errors':{'G20':'PRIVATE_ERROR'}}}) as runner,patch.object(d,'run') as default_runner,redirect_stdout(out):
            self.assertEqual(d.main(args),0)
        runner.assert_called_once();default_runner.assert_not_called()
        self.assertEqual(json.loads(out.getvalue()),{'status':'PRIVATE_DAILY_COMPLETE','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'})
        workflow=(Path(__file__).resolve().parents[1]/'.github/workflows/gdt-personal-daily.yml').read_text()
        self.assertIn('args=(--expanded-private)', workflow)
        self.assertIn("vars.GDT_ENABLE_PERSONAL_DAILY == 'true'",workflow)
        self.assertNotIn('upload-artifact',workflow)

    def test_private_gap_summary_survives_backup_without_public_log(self):
        gaps={'H4_aux_candidate_status_counts':{'H4_CANDIDATE_UNBOUND':1},
              'conditional_cost_capacity':{'actual_costs':'UNKNOWN','formal_net_RR':'UNKNOWN'}}
        def scan(root,assets,out):
            return {**self.scan(root,assets,out),'formal_gap_summary':gaps}
        result=d.run(self.root/'first',self.store,lambda:None,now=self.now,allow_new=True,
                     capture=self.capture,scan=scan,archive_report=lambda o,r:list(o.iterdir()))
        self.assertEqual(result['report']['formal_gap_summary'],gaps)
        self.assertEqual(result['status'],'PRIVATE_DAILY_COMPLETE')
        _,manifest=b.latest(self.store,d.DATA)
        keys=[k for k in manifest['files'] if k.endswith('.run-summary.json')]
        self.assertEqual(len(keys),1)
        target=self.root/'summary.json'
        b.reconstruct(self.store,manifest,keys[0],target)
        self.assertEqual(json.loads(target.read_bytes())['report']['formal_gap_summary'],gaps)
        out=io.StringIO()
        with patch.object(d.backup,'DriveStore',return_value=None),patch.object(d,'run',return_value=result),redirect_stdout(out):
            self.assertEqual(d.main(['--state',str(self.root/'first'),'--credentials',str(self.root/'secret'),'--manual']),0)
        self.assertEqual(json.loads(out.getvalue()),{'status':'PRIVATE_DAILY_COMPLETE','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'})
