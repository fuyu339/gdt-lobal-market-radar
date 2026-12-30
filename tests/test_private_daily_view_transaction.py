"""New compact report delivery, synthetic fixtures/local store only."""
from datetime import datetime,timezone
from unittest import TestCase
from src.research_simplified import hybrid_private_daily_view as v

class DailyViewTransaction(TestCase):
    def test_delayed_logical_date_and_backup_reference_mark_separate(self):
        from tests.test_hybrid_private_daily_view import PrivateDailyView
        fixture=PrivateDailyView().fixture()
        # Test a real report renderer with explicit synthetic-only input first.
        clock=datetime(2026,12,31,16,tzinfo=timezone.utc) # Jan1 Adelaide
        txt=v.render(fixture,analysis_at=clock,report_receipt_sha256='a'*64,synthetic=True,report_day='2026-12-31').decode()
        self.assertTrue(txt.startswith(v.FIXTURE_MARK+' 2026-12-31'))
        self.assertIn('日报归属日与实际分析日不同',txt);self.assertIn('2027-01-01',txt)
        # Empty ordinary report fixture to check production label semantics;
        # no synthetic candidate or market data is promoted.
        fixture.update(lane='PRIVATE_CURRENT_PRODUCT',pair_rows=[],boards={'new':{'global':[],'etf':[]}},
                       report_source={'mode':'MAC_OFFLINE_BACKUP_REFERENCE','backup_marker_day':'2026-12-31'})
        ref=v.render(fixture,analysis_at=clock,report_receipt_sha256='b'*64,report_day='2026-12-31').decode()
        self.assertTrue(ref.startswith(v.BACKUP_MARK+' 2026-12-31'));self.assertIn('本地无联网采集',ref)
        self.assertFalse(ref.startswith(v.PRIVATE_MARK))
