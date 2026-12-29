"""Actual synthetic subprocess replay of independently pinned v1.2 report."""
import json,subprocess,sys,unittest
from tests import test_hybrid_phase_archive as fixture
from src.research_simplified import hybrid_phase_archive as archive

class PairedArchiveRecovery(unittest.TestCase):
    def setUp(self):
        self.f=fixture.TestPhaseArchive()
        self.f.setUp()
        self.addCleanup(self.f.tearDown)

    def invoke(self,pin=None,synthetic=True):
        f=self.f
        argv=[sys.executable,'-B','-m','src.research_simplified.hybrid_archive_recover',
              '--archive-kind','paired-v1.2','--report',str(f.path),'--index-root',str(f.data),
              '--receipt-sha256',pin or f.pin]
        if synthetic:argv.append('--synthetic')
        proc=subprocess.run(argv,capture_output=True,text=True,check=False)
        self.assertEqual(proc.stderr,'')
        return proc.returncode,json.loads(proc.stdout)

    def test_restart_and_exact_duplicate(self):
        rc,x=self.invoke()
        self.assertEqual(rc,0)
        self.assertEqual(x['status'],'APPEND_PRIVATE_PHASE_ARCHIVE_INDEXED')
        self.assertEqual(x['event_count'],2)
        self.assertEqual(x['new_board_asset_counts'],{'global':1,'etf':0})
        self.assertEqual(x['actual_0830'],'NOT_RUN')
        self.assertEqual(x['current_report_freshness'],'NOT_ESTABLISHED')
        self.assertEqual((x['requests'],x['credential_accesses'],x['score_recalculations']),(0,0,0))
        rc,y=self.invoke()
        self.assertEqual((rc,y['status'],y['report_id']),(0,'EXACT_DUPLICATE_NOOP',x['report_id']))
        self.assertEqual(archive.status(self.f.data,synthetic=True)['report_count'],1)
        print('PAIRED_ARCHIVE_RESTART',x['status'],y['status'],x['event_count'],x['new_board_asset_counts'])

    def test_untrusted_pin_wrong_lane_and_tamper_block(self):
        for opts in ({'pin':'0'*64},{'synthetic':False}):
            rc,x=self.invoke(**opts)
            self.assertEqual((rc,x['status']),(3,'ARCHIVE_RECOVERY_BLOCKED_OR_UNKNOWN'))
        f=self.f.path/'paired-report.zh.html';f.write_bytes(f.read_bytes()+b'tampered')
        rc,x=self.invoke()
        self.assertEqual((rc,x['status']),(3,'ARCHIVE_RECOVERY_BLOCKED_OR_UNKNOWN'))
        self.assertFalse((self.f.data/archive.DB).exists())
        print('PAIRED_ARCHIVE_BLOCKED',3,'NO_DB_CREATED')
