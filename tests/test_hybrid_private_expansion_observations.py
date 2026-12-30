"""Private post-report receipts survive fresh host and Mac backup, no actual provider."""
import sqlite3,unittest,json
from contextlib import closing
from tests import test_hybrid_personal_same_day_resume as fixture
from tests.test_hybrid_personal_expansion_daily import policy
from src.research_simplified import hybrid_personal_daily as daily,hybrid_simple_backup as b,hybrid_personal_expansion_observations as obs
from deploy.macos import coverage_status
class ExpansionObservations(unittest.TestCase):
    def test_persisted_actual_stage_counts_and_reader_leave_report_unchanged(self):
        h=fixture.SameDayResume();h.setUp();self.addCleanup(h.doCleanups)
        r=h.run_daily('one',True);self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE')
        old=h.manifest();policy(h.root,h.f.t,h.store);n=len(h.f.calls)
        r=h.run_daily('two');self.assertEqual(r['status'],'ALREADY_COMPLETE_CLOUD_BACKUP')
        h.assert_report_same(old,h.manifest());self.assertEqual(h.scans,1)
        self.assertEqual([(q['symbol'],q['interval']) for _,route,q in h.f.calls[n:] if route=='/time_series'],[('GBP/CAD','1day'),('GBP/CAD','4h')])
        state=b.private(h.root/'mac');self.assertEqual(b.pull(state,h.store,daily.DATA)['status'],'MAC_DAILY_BACKUP_OK')
        r=coverage_status.collect(state,b.day());self.assertEqual(r['status'],'PRIVATE_BACKUP_COLLECTION_STATUS_READY')
        self.assertEqual(len(r['coverage']),69);rows={x['asset']:x for x in r['coverage']}
        self.assertEqual(rows['G31']['stored_unique_price_label_counts'],{'D1':1,'H4':1})
        self.assertEqual(rows['G31']['storage_status'],'STORED_CAPTURE_NOT_FORMAL_ADMISSION')
        self.assertEqual(rows['G31']['reported_daily_status'],'NOT_RUN_PENDING_PRIVATE_PRICE_RIGHTS_OR_CAPTURE')
        self.assertEqual(r['assets_with_stored_price_labels'],2)
        stages=r['recent_optional_stage_receipts'];self.assertEqual(len(stages),6)
        first=next(x for x in stages if x['stage']=='first_read')
        self.assertEqual(first['valid_page_rows_sum'],2);self.assertEqual({x['asset']for x in first['page_observations']},{'G31'})
        self.assertTrue(all('body_sha256' not in x for x in first['page_observations']))
        self.assertEqual(r['market_API_calls'],0);self.assertEqual(r['Drive_calls'],0);self.assertTrue(r['source_snapshot_unchanged'])
        n=len(h.f.calls);h.run_daily('three');self.assertEqual(len(h.f.calls),n)
        with closing(sqlite3.connect(h.root/'three'/'data'/daily.EXTRA[0]))as q:
            self.assertEqual(len(obs.read(q)),6)
    def test_safe_reader_detects_local_receipt_corruption(self):
        h=fixture.SameDayResume();h.setUp();self.addCleanup(h.doCleanups)
        h.run_daily('one',True)
        with closing(sqlite3.connect(h.root/'one'/'data'/daily.EXTRA[0]))as q:
            with q:q.execute("UPDATE expansion_stage_receipts SET receipt_json='{}'")
            with self.assertRaisesRegex(ValueError,'EXPANSION_RECEIPT_HASH'):obs.read(q)
