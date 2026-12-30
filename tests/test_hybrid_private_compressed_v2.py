"""Optional physical compression only; exact logical V2 preservation."""
import hashlib,json,os,unittest,zlib
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
from tests import test_hybrid_phase_segmented_archive_v2 as rawtests
from src.research_simplified import hybrid_phase_segmented_archive_v2 as v2,hybrid_personal_daily as daily,hybrid_simple_backup as backup
class CompressedV2(unittest.TestCase):
    def setUp(self):
        self.h=rawtests.TestV2();self.h.setUp();self.addCleanup(self.h.doCleanups)
    def test_exact_logical_restore_and_physical_pins(self):
        h=self.h;r=v2.archive(h.src,h.dest,source_receipt_sha256=h.pin,compress=True)
        m=json.loads((h.dest/'manifest.json').read_bytes())
        entries=[e for f in m['files'] for e in f['segments']]
        self.assertTrue(any(e.get('encoding')=='zlib' for e in entries))
        self.assertLess(sum(v2._physical(e)[0] for e in entries),sum(e['bytes'] for e in entries))
        for row in v2.verified_files(h.dest,manifest_sha256=r['manifest_sha256'],source_receipt_sha256=h.pin):
            data=row['path'].read_bytes();self.assertEqual(len(data),row['bytes']);self.assertEqual(hashlib.sha256(data).hexdigest(),row['sha256'])
        def sink(name,chunks):
            with (h.src/name).open('rb') as f:
                for chunk in chunks:self.assertEqual(f.read(len(chunk)),chunk)
                self.assertFalse(f.read(1))
        v2.restore_to(h.dest,manifest_sha256=r['manifest_sha256'],source_receipt_sha256=h.pin,sink=sink)
        self.assertEqual(v2.archive(h.src,h.dest,source_receipt_sha256=h.pin,compress=True),r)
        e=next(e for e in entries if e.get('encoding')=='zlib');p=h.dest/e['name'];data=p.read_bytes();p.write_bytes(b'X'+data[1:])
        with self.assertRaisesRegex(ValueError,'V2_SEGMENT_HASH_SIZE'):v2.verify(h.dest,manifest_sha256=r['manifest_sha256'],source_receipt_sha256=h.pin)
    def test_bounded_decode_and_unknown_encoding(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'0000.seg';raw=zlib.compress(b'X'*1000);backup.write(p,raw)
            e={'ordinal':0,'name':p.name,'bytes':32,'sha256':'a'*64,'encoding':'zlib','stored_bytes':len(raw),'stored_sha256':hashlib.sha256(raw).hexdigest()}
            with self.assertRaisesRegex(ValueError,'V2_COMPRESSED_STREAM'):v2._read_segment(Path(d),e)
            e['encoding']='unknown'
            with self.assertRaisesRegex(ValueError,'V2_SEGMENT_ENCODING'):v2._read_segment(Path(d),e)
    def test_private_daily_archive_backup_and_restore_compatibility(self):
        h=self.h;p,pin=h._private_fixture()
        with patch.dict(os.environ,{'GDT_PRIVATE_REPORT_COMPRESS':'true'}):
            fs=daily.archive_for_backup(p,{'private_report_receipt_sha256':pin})
        with TemporaryDirectory() as d:
            root=Path(d);snap=backup.private(root/'snapshot')
            for x in fs:backup.write(snap/x.name,x.read_bytes())
            r=daily.restore_v2_from_snapshot(snap,root/'restored')
            self.assertEqual(r['production'],'PRIVATE_ARCHIVE_VERIFIED_ONLY')
            m=json.loads((root/'restored'/'manifest.json').read_bytes())
            self.assertTrue(any(e.get('encoding')=='zlib' for f in m['files'] for e in f['segments']))
    def test_interrupted_compressed_stage_resumes_without_rewrite(self):
        h=self.h;original=v2._write;n=0
        def interrupt(path,data):
            nonlocal n
            n+=1
            if n==2:raise RuntimeError('FIXTURE_INTERRUPT')
            return original(path,data)
        with patch.object(v2,'_write',side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError,'FIXTURE_INTERRUPT'):
                v2.archive(h.src,h.dest,source_receipt_sha256=h.pin,compress=True)
        stage=h.dest.with_name(h.dest.name+'.partial');first=stage/'0000.seg';pin=hashlib.sha256(first.read_bytes()).hexdigest()
        self.assertFalse(h.dest.exists())
        r=v2.archive(h.src,h.dest,source_receipt_sha256=h.pin,compress=True)
        self.assertEqual(hashlib.sha256((h.dest/'0000.seg').read_bytes()).hexdigest(),pin)
        self.assertEqual(v2.verify(h.dest,manifest_sha256=r['manifest_sha256'],source_receipt_sha256=h.pin),r)
