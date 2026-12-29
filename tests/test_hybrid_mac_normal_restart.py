"""Only the newly affected Mac health/restart behavior; no real network."""
from tests.test_hybrid_personal_recovery_entry import RecoveryEntry
from src.research_simplified import hybrid_simple_mac_recovery as r,hybrid_simple_backup as b,hybrid_personal_daily as d
from unittest.mock import patch
from types import SimpleNamespace
from datetime import datetime,timezone
import json,unittest

class NewMacRestart(unittest.TestCase):
    def setUp(self):
        # Reuse only fixture setup, not already accepted recovery test methods.
        self.f=RecoveryEntry();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.restarts=0
    def restart(self):self.restarts+=1;return True
    def assist(self,*,failed=True,idle=True,restart=None):
        return r.mac_backup_or_assist(self.f.mac,self.f.store,d.DATA,d.EXTRA,no_active_job=lambda:idle,
                    dispatch=self.f.callback,normal_failed=lambda:failed,restart=restart or self.restart)
    def test_failed_job_valid_current_with_same_day_backup_normal_only(self):
        with patch.object(b,'day',return_value='2026-12-29'):
            self.assertEqual(self.assist(idle=True)['status'],'MAC_NORMAL_RESTART_ACCEPTED')
            self.assertEqual(self.assist(idle=True)['status'],'NORMAL_RESTART_ALREADY_REQUESTED_OR_UNKNOWN')
        self.assertEqual(self.restarts,1);self.assertEqual(self.f.dispatches,0)
        self.assertEqual(self.f.store.names(r.PROPOSAL),[])
    def test_normal_restart_unknown_is_not_repeated(self):
        def unknown():self.restarts+=1;raise ValueError('NORMAL_RESTART_UNKNOWN')
        with patch.object(b,'day',return_value='2026-12-29'):
            with self.assertRaisesRegex(ValueError,'NORMAL_RESTART_UNKNOWN'):self.assist(restart=unknown)
            self.assertEqual(self.assist()['status'],'NORMAL_RESTART_ALREADY_REQUESTED_OR_UNKNOWN')
        self.assertEqual(self.restarts,1);self.assertEqual(self.f.dispatches,0)
    def test_same_day_metadata_damage_verified_before_recovery(self):
        self.f.damage_current()
        with patch.object(b,'day',return_value='2026-12-29'):
            self.assertEqual(self.assist(failed=False)['status'],'MAC_RECOVERY_DISPATCH_ACCEPTED')
        self.assertEqual(self.restarts,0);self.assertEqual(self.f.dispatches,1)
    def test_healthy_same_day_no_data_redownload(self):
        with patch.object(b,'day',return_value='2026-12-29'),patch.object(b,'reconstruct',side_effect=AssertionError('unexpected complete redownload')):
            self.assertEqual(self.assist(failed=False)['status'],'ALREADY_BACKED_UP_TODAY')
        self.assertEqual(self.restarts,0);self.assertEqual(self.f.dispatches,0)
    def test_active_normal_job_and_transport_unknown_no_dispatch(self):
        with patch.object(b,'day',return_value='2026-12-29'):
            with self.assertRaisesRegex(ValueError,'CLOUD_JOB_ACTIVE'):self.assist(idle=False)
            with patch.object(self.f.store,'names',side_effect=ValueError('DRIVE_UNAVAILABLE_NOT_CORRUPT')):
                with self.assertRaisesRegex(ValueError,'UNAVAILABLE'):self.assist()
        self.assertEqual(self.restarts,0);self.assertEqual(self.f.dispatches,0)
    def test_native_failure_skips_inactive_season_and_no_private_input(self):
        def response(obj):return SimpleNamespace(returncode=0,stdout=json.dumps(obj).encode())
        runs=[{'id':2,'head_branch':'main','status':'completed','created_at':'2026-12-29T22:30:00Z'},
              {'id':1,'head_branch':'main','status':'completed','created_at':'2026-12-29T21:35:00Z'}]
        skipped={'total_count':1,'jobs':[{'name':'private','conclusion':'success','steps':[{'name':'Run private daily scan and backup','conclusion':'skipped'}]}]}
        failed={'total_count':1,'jobs':[{'name':'private','conclusion':'failure','steps':[]}]}
        with patch.object(b,'day',return_value='2026-12-30'),patch.object(r.subprocess,'run',side_effect=[response({'workflow_runs':runs}),response(skipped),response(failed)]):
            self.assertTrue(r.normal_daily_failed('synthetic-owner/synthetic-repo','fixture.yml'))
        with patch.object(r.subprocess,'run',return_value=SimpleNamespace(returncode=0)) as proc:
            self.assertTrue(r.dispatch_normal('synthetic-owner/synthetic-repo','fixture.yml'))
            self.assertEqual(proc.call_args.args[0][-4:],['-f','recover_private=false','-f','initial_seed=false'])
    def test_launchagent_upgrade_preview_private_mode_and_assist_cli(self):
        import os,plistlib,sys,tempfile
        from pathlib import Path
        from deploy.macos import simple_backup_launchd as agent
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);out=root/'launch.plist';gh=root/'gh';gh.write_bytes(b'fixture');gh.chmod(0o700)
            args=['simple_backup_launchd','--repo',t,'--python',sys.executable,'--state',t,'--credentials',t,
                  '--database','current-product.sqlite','--out',str(out),'--assist-recovery','--expected-folder','fixture-folder',
                  '--github-repo','synthetic-owner/synthetic-repo','--workflow','fixture.yml','--gh',str(gh)]
            with patch.object(sys,'argv',args):agent.main()
            self.assertEqual(out.stat().st_mode & 0o777,0o600)
            obj=plistlib.loads(out.read_bytes())
            self.assertEqual(obj['Label'],'com.gdt.private-daily-backup')
            self.assertEqual(obj['Umask'],0o077);self.assertTrue(obj['RunAtLoad']);self.assertEqual(obj['StartInterval'],3600)
            self.assertIn('assist',obj['ProgramArguments']);self.assertIn(str(gh),obj['ProgramArguments'])
            with patch.object(sys,'argv',args),self.assertRaises(FileExistsError):agent.main()
