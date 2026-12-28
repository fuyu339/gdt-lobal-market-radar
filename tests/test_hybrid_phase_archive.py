"""Private index receipts and uniqueness; fixed synthetic report, no data source."""
from copy import deepcopy
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import tempfile,sqlite3,unittest
from unittest.mock import patch
from src.research_simplified import hybrid_phase_archive as a
from src.research_simplified import hybrid_phase_paired_report as p
from src.research_simplified import hybrid_stage_score_v12 as v12
from tests.test_hybrid_phase_paired_report import A,E,scope,NOW
from tests.test_hybrid_stage_score import detail

class TestPhaseArchive(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name).resolve()
        self.data=self.root/'data';self.reports=self.root/'reports'
        for q in (self.data,self.reports):q.mkdir(mode=0o700)
        # Archive-only synthetic control: rank proof fixture tests storage of
        # 2 qualified rows for one asset, not actual source scoring ability.
        candidates=[]
        for m in ('PA','G3'):
            d=detail(m);d.update(execution_period='D1',physical_id='PHYSICAL_'+m,layout_geometry_bounds=[101.234567,102.234567])
            candidates.append(d)
        def predetermined(c,old,model):
            n=model.assess_detail(c);n.update(score_lower=75.,score_upper=80.,display_eligible=True,
                v1_0_score_lower=75.,v1_0_score_upper=80.,v1_0_display_eligible=True,
                v1_1_score_lower=75.,v1_1_score_upper=80.,v1_1_display_eligible=True)
            return n
        with patch.object(p,'_new',side_effect=predetermined):
            self.report=p._build([scope(A,candidates)],synthetic=True,fixture_roster=[A,E],now=NOW,
                model_definition_sha=v12.DEFINITION_SHA256)
        self.path=self.reports/'a';p._write(self.report,self.path)
        self.pin=sha256((self.path/'receipt.json').read_bytes()).hexdigest()
    def tearDown(self):self.tmp.cleanup()

    def test_private_append_exact_duplicate_conflict_and_metadata_only(self):
        x=a.index(self.path,self.data,expected_receipt_sha256=self.pin,synthetic=True)
        self.assertEqual(x['status'],'APPEND_PRIVATE_PHASE_ARCHIVE_INDEXED')
        self.assertEqual(x['event_count'],2)
        self.assertEqual(x['new_board_asset_counts'],{'global':1,'etf':0})
        self.assertEqual(a.index(self.path,self.data,expected_receipt_sha256=self.pin,synthetic=True)['status'],'EXACT_DUPLICATE_NOOP')
        self.assertEqual(a.status(self.data,synthetic=True)['event_count'],2)
        db=self.data/a.DB
        self.assertEqual(db.stat().st_mode&0o777,0o600)
        with closing(sqlite3.connect(db)) as c:
            serialized=''.join(c.iterdump())
            self.assertNotIn('101.234567',serialized)
            self.assertNotIn('layout_geometry_bounds',serialized)
            self.assertNotIn('subject_material',serialized)
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone(),('ok',))
        y=deepcopy(self.report);y['generated_at_utc']='2026-12-26T12:00:01+00:00'
        new=self.reports/'b';p._write(y,new)
        pin=sha256((new/'receipt.json').read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError,'REPORT_ID_CONFLICT'):a.index(new,self.data,expected_receipt_sha256=pin,synthetic=True)
        self.assertEqual(a.status(self.data,synthetic=True)['report_count'],1)

    def test_pin_tamper_mode_and_lane_fail_before_index(self):
        with self.assertRaisesRegex(ValueError,'RECEIPT_SHA'):a.index(self.path,self.data,expected_receipt_sha256='0'*64,synthetic=True)
        with self.assertRaisesRegex(ValueError,'RECEIPT_SCOPE'):a.index(self.path,self.data,expected_receipt_sha256=self.pin)
        f=self.path/'paired-report.zh.html';f.write_bytes(f.read_bytes()+b'tampered')
        with self.assertRaisesRegex(ValueError,'ARTIFACT_SHA'):a.index(self.path,self.data,expected_receipt_sha256=self.pin,synthetic=True)
        self.assertFalse((self.data/a.DB).exists())
