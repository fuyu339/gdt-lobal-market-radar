"""Independent fresh CLI recovery, no market data or existing archive writes."""
from hashlib import sha256
from pathlib import Path
import json,subprocess,sys,tempfile,unittest
from datetime import datetime,timezone,timedelta
from src.research_simplified import hybrid_private_report as report,hybrid_report_archive as archive
from tests import test_hybrid_private_report as f

class Recover(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        root=Path(t.name).resolve();self.data=root/'data';self.reports=root/'reports'
        self.data.mkdir(mode=0o700);self.reports.mkdir(mode=0o700)
        c=f.candidate('a','G5',60)
        c.update(physical_id='SYNTHETIC_PHYSICAL_A',structure_id='SYNTHETIC_STRUCTURE_A',snapshot_id='SYNTHETIC_SNAPSHOT_A')
        self.out=self.reports/'interrupted'
        d=report.build([f.scope(f.A,[c])],synthetic=True,fixture_roster=[f.A,f.E],
                       now=datetime.now(timezone.utc)-timedelta(minutes=2))
        report.write(d,self.out)
        self.receipt=self.out/'receipt.json';self.pin=sha256(self.receipt.read_bytes()).hexdigest()
        self.assertFalse((self.data/archive.DB).exists())
    def recover(self,pin,*,synthetic=True):
        cmd=[sys.executable,'-B','-m','src.research_simplified.hybrid_archive_recover',
             '--report',str(self.out),'--index-root',str(self.data),'--receipt-sha256',pin]
        if synthetic:cmd.append('--synthetic')
        x=subprocess.run(cmd,capture_output=True,text=True)
        d=json.loads(x.stdout)
        for k in ('requests','credential_accesses','score_recalculations'):self.assertEqual(d[k],0)
        self.assertEqual(d['actual_0830'],'NOT_RUN');self.assertEqual(d['M5'],'LOCKED')
        return x.returncode,d
    def test_independent_recovery_and_exact_retry(self):
        first=self.recover(self.pin);self.assertEqual(first[0],0)
        self.assertEqual(first[1]['status'],'APPEND_PRIVATE_ARCHIVE_INDEXED')
        retry=self.recover(self.pin);self.assertEqual(retry[0],0)
        self.assertEqual(retry[1]['status'],'EXACT_DUPLICATE_NOOP')
        self.assertEqual(retry[1]['report_id'],first[1]['report_id'])
        state=archive.status(self.data,synthetic=True)
        self.assertEqual((state['report_count'],state['event_count']),(1,1))
        self.assertEqual(state['current_report_freshness'],'NOT_ESTABLISHED')
    def test_pin_wrong_lane_and_artifact_tampering_fail_closed(self):
        self.assertEqual(self.recover('0'*64)[0],3)
        self.assertEqual(self.recover(self.pin,synthetic=False)[0],3)
        (self.out/'report.zh.html').write_text('changed')
        self.assertEqual(self.recover(self.pin)[0],3)
        self.assertFalse((self.data/archive.DB).exists())
    def test_self_rehashed_receipt_cannot_replace_original_pin(self):
        r=json.loads(self.receipt.read_bytes());r['file_sha256']['report.zh.html']='0'*64
        self.receipt.write_text(json.dumps(r))
        self.assertEqual(self.recover(self.pin)[0],3)
        self.assertFalse((self.data/archive.DB).exists())
    def test_real_runner_reports_writer_pin_on_index_failure_without_replay(self):
        from unittest.mock import patch
        from src.research_simplified.hybrid_run import archive_written_report
        original=json.loads(self.receipt.read_bytes())
        with patch.object(archive,'index',side_effect=OSError('simulated failure')) as index:
            result,ok=archive_written_report(self.out,self.data,original)
        self.assertFalse(ok);self.assertEqual(index.call_count,1)
        self.assertEqual(result['recovery_receipt_sha256'],self.pin)
        self.assertEqual(result['status'],'REPORT_WRITTEN_INDEX_FAILED_CLOSED')
        self.assertFalse((self.data/archive.DB).exists())
