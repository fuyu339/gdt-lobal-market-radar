"""Synthetic native workflow boundary, real SQLite and private local store."""
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import os,sqlite3,unittest,json
from src.research_simplified import hybrid_personal_daily as d
from src.research_simplified import hybrid_simple_backup as b
from src.research_simplified import hybrid_simple_mac_recovery as r

class RecoveryEntry(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.cloud=b.private(self.root/'cloud');self.mac=b.private(self.root/'mac')
        self.store=b.LocalStore(self.root/'store');self.calls=0
        self.now=datetime(2026,12,29,22,tzinfo=timezone.utc)
        self.day=d._stamp(self.now)
        self.dispatches=0
        self.first=d.run(self.cloud,self.store,lambda:None,allow_new=True,now=self.now,
                         capture=self.capture,scan=self.scan,archive_report=lambda o,r:list(o.iterdir()))
        self.assertEqual(self.first['status'],'PRIVATE_DAILY_COMPLETE')
        with patch.object(b,'day',return_value='2026-12-29'):
            self.assertEqual(b.pull(self.mac,self.store,d.DATA)['status'],'MAC_DAILY_BACKUP_OK')
    def capture(self,root,**kwargs):
        self.calls+=1
        for name in (d.DATA,d.EXTRA[0]):
            p=root/name
            if not p.exists():os.close(os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600))
            with closing(sqlite3.connect(p)) as c:
                c.execute('CREATE TABLE IF NOT EXISTS fixture(x INTEGER)');c.execute('INSERT INTO fixture VALUES (1)');c.commit()
        return {'status':'SYNTHETIC_ONLY','actual_requests':0,'confirmed_http_200':0,'db_integrity':'ok'}
    def scan(self,root,assets,output):
        output.mkdir(mode=0o700);b.write(output/'fixture.json',b'{}')
        return {'status':'PRIVATE_PERSONAL_REPORT_WRITTEN','total_candidates':0}
    def callback(self):
        self.dispatches+=1;return True
    def damage_current(self):
        # Latest quota is newer than the one Mac saved; must never rewind.
        with closing(sqlite3.connect(self.cloud/'data'/d.EXTRA[0])) as c:
            c.execute('INSERT INTO fixture VALUES (99)');c.commit()
        b.publish(self.cloud,self.store,d.DATA,extra_databases=d.EXTRA)
        _,m=b.latest(self.store,d.DATA);p=self.store.root/(b.PREFIX+'chunk-'+m['files'][d.DATA]['segments'][0][0])
        p.write_bytes(b'corrupt')
    def assist(self,dispatch=None,active=False):
        with patch.object(b,'day',return_value='2026-12-30'):
            return r.mac_backup_or_assist(self.mac,self.store,d.DATA,d.EXTRA,no_active_job=lambda:not active,dispatch=dispatch or self.callback)
    def test_full_entry_reruns_same_day_and_keeps_newer_quota(self):
        self.damage_current()
        self.assertEqual(self.assist()['status'],'MAC_RECOVERY_DISPATCH_ACCEPTED')
        self.assertEqual(self.assist()['status'],'RECOVERY_ALREADY_REQUESTED_OR_UNKNOWN')
        self.assertEqual(self.dispatches,1)
        fresh=b.private(self.root/'fresh')
        gaps={'H4_aux_candidate_status_counts':{'H4_AUDIT_FAILED':1},'conditional_cost_capacity':{'formal_net_RR':'UNKNOWN'}}
        def scan(state,assets,output):return {**self.scan(state,assets,output),'formal_gap_summary':gaps}
        def daily(state,store,key):
            return d.run(state,store,key,now=self.now,capture=self.capture,scan=scan,archive_report=lambda o,r:list(o.iterdir()))
        out=r.cloud_receive_and_run(fresh,self.store,lambda:None,run_daily=daily)
        self.assertEqual(out['status'],'PRIVATE_DAILY_COMPLETE')
        self.assertEqual(out['recovery_status'],'CLOUD_RECOVERY_COMMITTED')
        self.assertEqual(self.calls,2)
        _,m=b.latest(self.store,d.DATA)
        keys=[k for k in m['files'] if k.endswith('.run-summary.json')]
        self.assertEqual(len(keys),1)
        receipt=self.root/'post-recovery-summary.json'
        b.reconstruct(self.store,m,keys[0],receipt)
        self.assertEqual(json.loads(receipt.read_bytes())['report']['formal_gap_summary'],gaps)
        with closing(sqlite3.connect(fresh/'data'/d.EXTRA[0])) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM fixture WHERE x=99').fetchone(),(1,))
        again=b.private(self.root/'again')
        self.assertEqual(r.cloud_receive_and_run(again,self.store,lambda:None,run_daily=daily)['status'],'ALREADY_COMPLETE_CLOUD_BACKUP')
        self.assertEqual(self.calls,2)
    def test_unknown_dispatch_no_replay_and_active_block(self):
        self.damage_current()
        with self.assertRaisesRegex(ValueError,'CLOUD_JOB_ACTIVE'):
            self.assist(active=True)
        def unknown():self.dispatches+=1;raise ValueError('RECOVERY_DISPATCH_UNKNOWN')
        with self.assertRaisesRegex(ValueError,'RECOVERY_DISPATCH_UNKNOWN'):self.assist(dispatch=unknown)
        self.assertEqual(self.assist()['status'],'RECOVERY_ALREADY_REQUESTED_OR_UNKNOWN')
        self.assertEqual(self.dispatches,1)
    def test_valid_remote_and_network_unknown_never_dispatch(self):
        self.assertEqual(self.assist()['status'],'MAC_DAILY_BACKUP_OK')
        with patch.object(self.store,'names',side_effect=ValueError('DRIVE_UNAVAILABLE_NOT_CORRUPT')):
            # New day: avoid the valid current-day local marker.
            with patch.object(b,'day',return_value='2026-12-31'):
                with self.assertRaisesRegex(ValueError,'UNAVAILABLE'):
                    r.mac_backup_or_assist(self.mac,self.store,d.DATA,d.EXTRA,no_active_job=lambda:True,dispatch=self.callback)
        self.assertEqual(self.dispatches,0)
    def test_native_input_never_includes_proposal_or_path(self):
        with patch.object(r.subprocess,'run') as call:
            call.return_value.returncode=0
            self.assertTrue(r.dispatch_recovery('synthetic-owner/synthetic-repo','gdt-personal-daily.yml'))
            args=call.call_args.args[0]
            self.assertEqual(args[-4:],['-f','recover_private=true','-f','initial_seed=false'])
            self.assertNotIn('proposal',str(args))
if __name__=='__main__':unittest.main()
