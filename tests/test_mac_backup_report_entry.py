import json,os,sqlite3,subprocess,sys,tempfile,unittest
from contextlib import closing
from pathlib import Path
from deploy.macos import verify_private_core_offline as v,private_state as ps
from src.research_simplified import hybrid_simple_backup as b
from tests.test_hybrid_personal_core import PersonalCoreReader
ROOT=Path(__file__).resolve().parents[1]
class BackupEntry(unittest.TestCase):
    def test_scan_command_recomputes_data_only_snapshot_without_mutation(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root=Path(tmp).resolve();state=b.private(root/'state');s=b.private(b.private(state/'backups')/'snapshot-20261230T123456123456Z')
            fixture=PersonalCoreReader('test_exact_raw_and_marker');fixture.setUp();self.addCleanup(fixture.doCleanups);fixture.c.execute('CREATE TABLE identity(k,v)');fixture.c.executemany('INSERT INTO identity VALUES (?,?)',{'schema':'GDT_HYBRID_PRIVATE_CUSTODY_V1','lane':'PRIVATE_CURRENT_PRODUCT','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}.items());fixture.c.commit()
            for name in v.EXPECTED_DBS:
                p=s/name
                with closing(sqlite3.connect(p)) as c:
                    if name==v.DB:fixture.c.backup(c)
                    else:c.execute('CREATE TABLE sample (x INTEGER)');c.commit()
                p.chmod(0o600)
            summary='test.run-summary.json';b.write(s/summary,b.canonical({'day':'2026-12-30','status':'PRIVATE_DATA_ONLY','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}));hashes={k:ps.digest(s/k) for k in (*v.EXPECTED_DBS,summary)}
            marker=s.parent/('day-2026-12-30-'+v.DB+'.json');b.write(marker,b.canonical({'directory':s.name,'sha256':hashes[v.DB],'databases':sorted(v.EXPECTED_DBS),'hashes':hashes}));pin=ps.digest(marker)
            cmd=['bash',str(ROOT/'deploy/macos/scan.command'),'--backup-report','2026-12-30'];env={**os.environ,'GDT_MAC_STATE':str(state),'GDT_PYTHON':sys.executable};p=subprocess.run(cmd,env=env,cwd=ROOT,capture_output=True,text=True,timeout=180)
            self.assertEqual(p.returncode,0,p.stdout+p.stderr);r=json.loads(p.stdout);self.assertEqual(r['status'],'MAC_OFFLINE_BACKUP_REPORT_READY');self.assertEqual(r['coverage_status'],'PARTIAL');self.assertEqual(r['actual_scopes'],1);self.assertFalse(r['actual_latest_market_verified']);self.assertEqual(r['formal_net_RR'],'UNKNOWN');self.assertEqual(r['market_API_calls'],0);self.assertEqual(r['Drive_calls'],0);self.assertTrue(Path(r['private_report_path']).is_file());self.assertEqual(ps.digest(marker),pin);self.assertEqual({k:ps.digest(s/k)for k in hashes},hashes)
