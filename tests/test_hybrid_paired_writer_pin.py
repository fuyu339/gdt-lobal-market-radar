"""Actual isolated archive CLI with writer-originated pin; no provider or market data."""
import json, subprocess, sys, unittest
from hashlib import sha256
from unittest.mock import patch
from src.research_simplified import hybrid_phase_archive as a
from src.research_simplified import hybrid_phase_paired_report as p
from tests import test_hybrid_phase_archive as fixture

class TestWriterPin(unittest.TestCase):
    def setUp(self):
        self.f=fixture.TestPhaseArchive()
        self.f.setUp()
        self.addCleanup(self.f.tearDown)

    def recover(self,path,pin):
        cmd=[sys.executable,'-B','-m','src.research_simplified.hybrid_archive_recover',
             '--archive-kind','paired-v1.2','--report',str(path),
             '--index-root',str(self.f.data),'--receipt-sha256',pin,'--synthetic']
        r=subprocess.run(cmd,capture_output=True,text=True,timeout=20)
        self.assertEqual(r.stderr,'')
        return r.returncode,json.loads(r.stdout)

    def test_exact_original_pin_recovers_without_recalculating(self):
        path=self.f.reports/'writer-pin'
        result=p._write(self.f.report,path)
        side=path.with_name(path.name+'.receipt-pin.json')
        pin=json.loads(side.read_text())['receipt_sha256']
        self.assertEqual(side.stat().st_mode&0o777,0o600)
        self.assertEqual(pin,result['recovery_receipt_sha256'])
        self.assertEqual(pin,sha256((path/'receipt.json').read_bytes()).hexdigest())
        self.assertFalse((self.f.data/a.DB).exists())
        rc,r=self.recover(path,pin)
        self.assertEqual((rc,r['status'],r['event_count']),(0,'APPEND_PRIVATE_PHASE_ARCHIVE_INDEXED',2))
        self.assertEqual(r['new_board_asset_counts'],{'global':1,'etf':0})
        self.assertEqual((r['requests'],r['credential_accesses'],r['score_recalculations']),(0,0,0))
        rc,r=self.recover(path,pin)
        self.assertEqual((rc,r['status']),(0,'EXACT_DUPLICATE_NOOP'))
        self.assertEqual(a.status(self.f.data,synthetic=True)['event_count'],2)

    def test_interruption_before_receipt_keeps_pin_but_cannot_index(self):
        path=self.f.reports/'interrupted'
        old=p.base._write
        def fault(q,data):
            if q.name=='receipt.json':
                raise OSError('SYNTHETIC_INTERRUPTION')
            return old(q,data)
        with patch.object(p.base,'_write',side_effect=fault),self.assertRaisesRegex(OSError,'SYNTHETIC_INTERRUPTION'):
            p._write(self.f.report,path)
        side=path.with_name(path.name+'.receipt-pin.json')
        self.assertTrue(side.exists())
        self.assertFalse((path/'receipt.json').exists())
        pin=json.loads(side.read_text())['receipt_sha256']
        rc,r=self.recover(path,pin)
        self.assertEqual((rc,r['status']),(3,'ARCHIVE_RECOVERY_BLOCKED_OR_UNKNOWN'))
        self.assertFalse((self.f.data/a.DB).exists())
        with self.assertRaises(ValueError):p._write(self.f.report,path)
