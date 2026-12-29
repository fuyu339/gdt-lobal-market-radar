"""Exact paired bytes, bounded hash and original archive cap; synthetic only."""
from hashlib import sha256
from pathlib import Path
import tempfile,unittest
from unittest.mock import patch
from src.research_simplified import hybrid_phase_paired_report as p
from src.research_simplified import hybrid_phase_archive as archive
from src.research_simplified import hybrid_report_archive as safe
from src.research_simplified import hybrid_private_report as base
from tests.test_hybrid_phase_paired_report import A,E,scope,NOW,c,mock_new


class PairedStreaming(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        with patch.object(p,'_new',side_effect=mock_new):
            self.report=p._build([scope(A,[c('a','G5',59),c('b','G3',71)]),scope(E,[c('d','G6',65)])],
                                 synthetic=True,fixture_roster=[A,E],now=NOW)

    def test_writer_never_materializes_whole_json_or_html_and_exact_hash(self):
        d=self.report
        d['pair_rows'][0]['detail']['risk_notes']=['合成<>&"😀\n','多行']
        original=base._json
        expected={'paired-report.json':original(d),'paired-report.zh.html':p._render(d),
                  'safe-summary.json':original(d['safe_summary'])}
        def guarded(value):
            self.assertIsNot(value,d);self.assertIsNot(value,d['safe_summary'])
            return original(value)
        path=self.root/'report'
        with patch.object(base,'_json',side_effect=guarded),patch.object(
                p,'_render',side_effect=AssertionError('EAGER_HTML_FORBIDDEN')):
            result=p._write(d,path)
        for name,raw in expected.items():
            self.assertEqual((path/name).read_bytes(),raw)
            self.assertEqual(result['file_receipt']['file_sha256'][name],sha256(raw).hexdigest())

    def test_json_stream_identical_unicode_and_finite_float(self):
        for obj in ([],{}, {'x':None,'a':[{},[],True,False,-0.0,1e-7,1e30,'中文😀<>&"\n']},
                    {'large':'示例'*140000,'ordered':{'z':2,'a':1}}):
            with self.subTest(type=type(obj).__name__):
                self.assertEqual(b''.join(p._json_chunks(obj)),base._json(obj))
        with self.assertRaises(ValueError):b''.join(p._json_chunks({'x':float('nan')}))

    def test_interrupted_stream_never_writes_recovery_pin_or_receipt(self):
        def interrupted(_):
            yield b'first-part'
            raise IOError('synthetic interrupted write')
        path=self.root/'interrupted'
        with patch.object(p,'_html_chunks',side_effect=interrupted):
            with self.assertRaises(IOError):p._write(self.report,path)
        self.assertTrue(path.exists())
        self.assertFalse((path/'receipt.json').exists())
        self.assertFalse(path.with_name(path.name+'.receipt-pin.json').exists())
        with self.assertRaises(ValueError):p._write(self.report,path)

    def test_oversized_sha_correct_html_rejected_by_unchanged_archive_cap(self):
        path=self.root/'oversized'
        result=p._write(self.report,path)
        html=path/'paired-report.zh.html'
        self.assertEqual(safe.MAX_BYTES,16*1024*1024)
        with html.open('r+b')as f:f.truncate(safe.MAX_BYTES+1)
        raw_sha=safe._hash_written_file(html,safe.MAX_BYTES+1)
        # Correct receipt and writer length alone cannot enlarge archive
        # admission; no JSON schema failure should hide the actual cap.
        receipt=result['file_receipt']
        receipt['file_sha256']['paired-report.zh.html']=raw_sha
        raw=base._json(receipt);(path/'receipt.json').write_bytes(raw)
        with self.assertRaisesRegex(ValueError,'ARCHIVE_PRIVATE_ARTIFACT'):
            archive._verify(path,sha256(raw).hexdigest(),True)
        with self.assertRaisesRegex(ValueError,'ARCHIVE_PRIVATE_ARTIFACT'):
            safe._hash_written_file(html,safe.MAX_BYTES)
        with self.assertRaisesRegex(ValueError,'ARCHIVE_PRIVATE_ARTIFACT'):
            safe._hash_file(html)
