"""Actual local shell/SQLite entry evidence on synthetic integers only."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import hashlib
import os
import sqlite3
import subprocess
import sys

from deploy.macos import private_state as state

ROOT=Path(__file__).resolve().parents[1]

class DurableBackup(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()/'state'
        self.env=os.environ|{'GDT_MAC_STATE':str(self.root),'GDT_PYTHON':sys.executable}
        state.init(self.root,ROOT)
        p=self.root/'data'/'fixture.sqlite'
        p.touch(mode=0o600)
        with closing(sqlite3.connect(p)) as db,db:
            db.execute('CREATE TABLE fixture(n INTEGER)')
            db.execute('INSERT INTO fixture VALUES(42)')
        self.src=p

    def tool(self,name,*args):
        return subprocess.run(['/bin/bash',str(ROOT/'deploy/macos'/name),*args],env=self.env,
                              check=False,text=True,capture_output=True,timeout=15)

    def backup(self):
        r=self.tool('backup.command',self.src.name)
        self.assertEqual(r.returncode,0,r.stderr)
        n=r.stdout.strip().split()[-1]
        b=self.root/'backups'/n
        side=b.with_name(b.name+'.sha256')
        self.assertEqual(side.read_text(),hashlib.sha256(b.read_bytes()).hexdigest()+'\n')
        self.assertEqual(b.stat().st_nlink,1)
        self.assertEqual(b.stat().st_mode&0o777,0o600)
        self.assertEqual(side.stat().st_mode&0o777,0o600)
        return b,side

    def test_actual_shell_commit_restore_and_orphan_fence(self):
        b,side=self.backup()
        restored=self.root/'data'/'restored.sqlite'
        r=self.tool('restore.command',b.name,restored.name)
        self.assertEqual(r.returncode,0,r.stderr)
        with closing(sqlite3.connect(restored)) as db:
            self.assertEqual(db.execute('SELECT n FROM fixture').fetchall(),[(42,)])
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchall(),[('ok',)])
        self.assertEqual(self.tool('restore.command',b.name,restored.name).returncode,3)
        # No sidecar means no completed backup, even when SQLite is valid.
        side.unlink()
        self.assertEqual(self.tool('restore.command',b.name,'orphan.sqlite').returncode,3)
        self.assertFalse((self.root/'data'/'orphan.sqlite').exists())

    def test_actual_shell_rejects_unbound_journal_and_tamper(self):
        b,side=self.backup()
        journal=b.with_name(b.name+'-journal')
        journal.write_bytes(b'fixture only')
        self.assertEqual(self.tool('restore.command',b.name,'unsafe.sqlite').returncode,3)
        self.assertFalse((self.root/'data'/'unsafe.sqlite').exists())
        journal.unlink()
        side.write_text('0'*64+'\n')
        self.assertEqual(self.tool('restore.command',b.name,'tampered.sqlite').returncode,3)
        self.assertFalse((self.root/'data'/'tampered.sqlite').exists())

    def test_source_changed_during_restore_before_link_is_blocked(self):
        b,side=self.backup()
        target=self.root/'data'/'changed.sqlite'
        expected=side.read_text().strip()
        original=state.verify_immutable_backup
        seen=0
        def check(path,digest):
            nonlocal seen
            seen+=1
            if seen==2:
                with path.open('ab') as f:f.write(b'changed')
            return original(path,digest)
        with mock.patch.object(state,'verify_immutable_backup',side_effect=check):
            with self.assertRaisesRegex(ValueError,'BACKUP_DIGEST_MISMATCH'):
                state.sqlite_snapshot(b,target,expected_source_sha=expected)
        self.assertFalse(target.exists())
        self.assertFalse(any(target.parent.glob('.gdt-snapshot-*')))
