"""Private archive append/no overwrite tests, existing synthetic score fixture."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta,datetime,timezone
from src.research_simplified import hybrid_report_archive as archive, hybrid_private_report as report
from tests import test_hybrid_private_report as f

class PrivateArchive(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.data=self.root/'data';self.reports=self.root/'reports'
        for p in (self.data,self.reports):p.mkdir(mode=0o700)
        self.base=datetime.now(timezone.utc)-timedelta(minutes=2)
    def make(self,name,*,score=60,now=None):
        c=f.candidate('a','G5',score)
        c.update(physical_id='SYNTHETIC_PHYSICAL_A',structure_id='SYNTHETIC_STRUCTURE_A',snapshot_id='SYNTHETIC_SNAPSHOT_A')
        d=report.build([f.scope(f.A,[c])],synthetic=True,fixture_roster=[f.A,f.E],now=self.base if now is None else now)
        out=self.reports/name;receipt=report.write(d,out)
        return out,receipt
    def test_append_duplicate_conflict_and_no_cross_capture_revival(self):
        self.assertIsNone(archive.status(self.data,synthetic=True)['report_count'])
        p,r=self.make('one');v=archive.index(p,self.data,expected_receipt=r,synthetic=True)
        self.assertEqual(v['status'],'APPEND_PRIVATE_ARCHIVE_INDEXED')
        self.assertEqual(archive.index(p,self.data,expected_receipt=r,synthetic=True)['status'],'EXACT_DUPLICATE_NOOP')
        conflict,cr=self.make('conflict',score=61)
        with self.assertRaisesRegex(ValueError,'REPORT_ID_CONFLICT'):
            archive.index(conflict,self.data,expected_receipt=cr,synthetic=True)
        p2,r2=self.make('later',now=self.base+timedelta(minutes=1))
        self.assertEqual(archive.index(p2,self.data,expected_receipt=r2,synthetic=True)['status'],'APPEND_PRIVATE_ARCHIVE_INDEXED')
        s=archive.status(self.data,synthetic=True)
        self.assertEqual((s['report_count'],s['event_count']),(2,2));self.assertEqual(s['current_report_freshness'],'NOT_ESTABLISHED')
        db=self.data/archive.DB;self.assertEqual(db.stat().st_mode&0o777,0o600)
        with sqlite3.connect(db) as c:
            events=[json.loads(x[0]) for x in c.execute('SELECT event_json FROM events')]
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone(),('ok',))
            self.assertEqual({x['cross_capture_identity'] for x in events},{'UNKNOWN_NOT_LINKED'})
            self.assertEqual({x['physical_id'] for x in events},{'SYNTHETIC_PHYSICAL_A'})
            self.assertTrue(all('reference_entry' not in x and 'reference_current_close' not in x for x in events))
        c.close()
    def test_corrupt_receipt_or_html_does_not_create_index(self):
        p,r=self.make('one')
        (p/'report.zh.html').write_text('tampered fixture')
        with self.assertRaisesRegex(ValueError,'ARTIFACT_SHA'):
            archive.index(p,self.data,expected_receipt=r,synthetic=True)
        self.assertFalse((self.data/archive.DB).exists())
        p2,r2=self.make('two')
        changed=dict(r2);changed['status']='NOT_COMPLETED'
        (p2/'receipt.json').write_text(json.dumps(changed))
        with self.assertRaisesRegex(ValueError,'RECEIPT_SCOPE'):
            archive.index(p2,self.data,expected_receipt=r2,synthetic=True)
        self.assertFalse((self.data/archive.DB).exists())
    def test_actual_cli_unregistered_never_indexes(self):
        out=self.reports/'real'
        p=subprocess.run([sys.executable,'-B','-m','src.research_simplified.hybrid_run','current','--runtime','mac','--asset','G18','--period','D1','--output',str(out),'--index-root',str(self.data)],capture_output=True,text=True)
        self.assertEqual(p.returncode,3);self.assertFalse(out.exists())
        self.assertFalse((self.data/archive.DB).exists())
        self.assertEqual(json.loads(p.stdout)['requests'],0)
