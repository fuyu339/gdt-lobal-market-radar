"""Synthetic source selection only; not a Mac or true market calculation."""
import json,os,plistlib,sqlite3,tempfile,unittest
from pathlib import Path
from deploy.macos import verify_private_core_offline as v, private_state
from src.research_simplified import hybrid_simple_backup as backup

class LocalCoreInput(unittest.TestCase):
    def test_snapshot_readonly_scope_and_reject_bad_pin(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root=Path(tmp).resolve()
            b=backup.private(root/'backups'); s=backup.private(b/'snapshot-20261230T123456123456Z')
            for name in v.EXPECTED_DBS:
                p=s/name
                with sqlite3.connect(p) as c:
                    c.execute('CREATE TABLE sample (x INTEGER)')
                    c.execute('INSERT INTO sample VALUES (1)')
                p.chmod(0o600)
            summary='test.run-summary.json'
            backup.write(s/summary,backup.canonical({'status':'PRIVATE_REPORT_READY','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','report':{'total_candidates':0}}))
            hashes={k:private_state.digest(s/k) for k in (*v.EXPECTED_DBS,summary)}
            marker=b/('day-2026-12-30-'+v.DB+'.json')
            m={'directory':s.name,'sha256':hashes[v.DB],'databases':sorted(v.EXPECTED_DBS),'hashes':hashes}
            backup.write(marker,backup.canonical(m))
            x=v.snapshot_from_marker(root,'2026-12-30',backup,private_state)
            self.assertEqual(x[0],s)
            self.assertEqual(x[3],{k:hashes[k] for k in (v.DB,summary)})
            self.assertEqual(private_state.digest(s/v.DB),hashes[v.DB])
            # Expected hash binding is not waived for an existing local backup.
            m['hashes'][v.DB]=m['sha256']='a'*64
            marker.write_bytes(backup.canonical(m))
            with self.assertRaisesRegex(ValueError,'BACKUP_DIGEST_MISMATCH'):
                v.snapshot_from_marker(root,'2026-12-30',backup,private_state)
    def test_scope_native_existing_launchagent_only(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root=Path(tmp).resolve(); p=root/'agent.plist'
            args=['python','-B','-m','src.research_simplified.hybrid_simple_backup','pull','--state',str(root/'state'),'--credentials','private-placeholder','--database',v.DB]
            obj={'Label':'com.gdt.private-daily-backup','ProgramArguments':args,'WorkingDirectory':str(root/'repo')}
            p.write_bytes(plistlib.dumps(obj))
            self.assertEqual(v.scope_from_plist(p),(root/'repo',root/'state'))
            obj['ProgramArguments'][4]='publish'
            p.write_bytes(plistlib.dumps(obj))
            with self.assertRaisesRegex(ValueError,'EXISTING_BACKUP_AGENT_REQUIRED'):
                v.scope_from_plist(p)
