"""Private synthetic segmented archive: no real market or remote calls."""
import hashlib
import json
import subprocess
import sys
import signal
from pathlib import Path
from copy import deepcopy
from src.research_simplified import hybrid_phase_paired_report as writer
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from tests.test_hybrid_phase_archive import TestPhaseArchive
from src.research_simplified import hybrid_phase_segmented_archive_v2 as v2
from src.research_simplified import hybrid_phase_archive as old

class TestV2(unittest.TestCase):
    def setUp(self):
        self.fixture = TestPhaseArchive()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.src = self.fixture.path
        self.pin = self.fixture.pin
        self.dest = self.fixture.root/'segmented'
    def archive(self):
        return v2.archive(self.src,self.dest,source_receipt_sha256=self.pin)
    def verify(self,pin):
        return v2.verify(self.dest,manifest_sha256=pin,source_receipt_sha256=self.pin)
    def change_manifest(self,modify):
        p=self.dest/'manifest.json'
        m=json.loads(p.read_bytes());modify(m)
        p.write_bytes(v2.safe._dump(m).encode())
        return hashlib.sha256(p.read_bytes()).hexdigest()
    def test_exact_rank_and_restore(self):
        original=old._verify(self.src,self.pin,True)
        r=self.archive()
        self.assertEqual(r['candidate_count'], original[0]['event_count'])
        self.assertEqual(len(original[0]['boards']['new']['global']),1)
        for model,pools in original[0]['boards'].items():
            for pool,rows in pools.items():
                self.assertEqual([x['candidate_id'] for x in rows],[x['candidate_id'] for x in r['boards'][model][pool]])
        def sink(name, chunks):
            with (self.src/name).open('rb') as f:
                for ch in chunks:self.assertEqual(f.read(len(ch)),ch)
                self.assertEqual(f.read(1),b'')
        v2.restore_to(self.dest,manifest_sha256=r['manifest_sha256'],source_receipt_sha256=self.pin,sink=sink)
        self.assertEqual(self.archive(),r)
    def _private_fixture(self, *, invalid=None):
        # Synthetic test data exercising explicit private-lane admission;
        # no real market, authority, or formal trade qualification.
        d=deepcopy(self.fixture.report)
        d['lane']=v2.safe.PRIVATE
        d['safe_summary']['lane']=v2.safe.PRIVATE
        cap='2026-12-26T11:00:00+00:00'
        if invalid=='clock':cap='2099-01-01T00:00:00+00:00'
        for c in d['coverage']:
            if 'COMPUTED' in c['strategy_status'].values():
                c.update(actual_capture_at=cap,last_market_label='2026-12-25',source='FIXTURE_ONLY',
                         source_frame_sha256='a'*64 if invalid!='source' else None)
        for row in d['pair_rows']:
            row.update(actual_capture_at=cap,last_market_label='2026-12-25',source='FIXTURE_ONLY')
        p=self.fixture.reports/'private'
        writer._write(d,p)
        pin=hashlib.sha256((p/'receipt.json').read_bytes()).hexdigest()
        return p,pin
    def test_private_lane_explicit_and_verified_files(self):
        p,pin=self._private_fixture()
        with self.assertRaisesRegex(ValueError,'RECEIPT_SCOPE'):
            v2.archive(p,self.dest,source_receipt_sha256=pin)
        r=v2.archive(p,self.dest,source_receipt_sha256=pin,synthetic=False)
        self.assertFalse(r['synthetic'])
        self.assertEqual(r['production'],'PRIVATE_ARCHIVE_VERIFIED_ONLY')
        with self.assertRaisesRegex(ValueError,'MANIFEST_SCOPE'):
            v2.verify(self.dest,manifest_sha256=r['manifest_sha256'],source_receipt_sha256=pin)
        f=v2.verified_files(self.dest,manifest_sha256=r['manifest_sha256'],source_receipt_sha256=pin,synthetic=False)
        self.assertEqual(len(f),r['segment_count']+1)
        for x in f:
            self.assertEqual(hashlib.sha256(x['path'].read_bytes()).hexdigest(),x['sha256'])
        meta,events=old._verify(p,pin,False)
        self.assertEqual(len(events),r['candidate_count'])
        self.assertEqual(len(meta['boards']['new']['global']),len(r['boards']['new']['global']))
    def test_private_source_binding_rejected(self):
        p,pin=self._private_fixture(invalid='source')
        with self.assertRaisesRegex(ValueError,'V2_SOURCE_BINDING'):
            v2.archive(p,self.dest,source_receipt_sha256=pin,synthetic=False)
        self.assertFalse(self.dest.exists())
    def test_private_future_capture_rejected(self):
        p,pin=self._private_fixture(invalid='clock')
        with self.assertRaisesRegex(ValueError,'ARCHIVE_CLOCK|V2_CAPTURE_CLOCK'):
            v2.archive(p,self.dest,source_receipt_sha256=pin,synthetic=False)
        self.assertFalse(self.dest.exists())
    def test_missing_duplicate_corruption_and_wrong_pin(self):
        r=self.archive();pin=r['manifest_sha256']
        with self.assertRaisesRegex(ValueError,'MANIFEST_PIN'):self.verify('0'*64)
        s=self.dest/'0001.seg';b=s.read_bytes();s.unlink()
        with self.assertRaisesRegex(ValueError,'DIRECTORY_SET'):self.verify(pin)
        s.write_bytes(b);s.chmod(0o600)
        extra=self.dest/'extra.seg';extra.write_bytes(b);extra.chmod(0o600)
        with self.assertRaisesRegex(ValueError,'DIRECTORY_SET'):self.verify(pin)
        extra.unlink();s.write_bytes(b'X'+b[1:])
        with self.assertRaisesRegex(ValueError,'SEGMENT_HASH_SIZE'):self.verify(pin)
    def test_resigned_manifest_order(self):
        self.archive()
        pin=self.change_manifest(lambda m:m['files'][1]['segments'][0].update(ordinal=0))
        with self.assertRaisesRegex(ValueError,'SEGMENT_ORDER'):self.verify(pin)
    def test_resigned_manifest_duplicate(self):
        self.archive()
        pin=self.change_manifest(lambda m:m['files'][1]['segments'].append(m['files'][1]['segments'][0]))
        with self.assertRaisesRegex(ValueError,'SEGMENT_ORDER'):self.verify(pin)
    def test_resigned_manifest_count(self):
        self.archive()
        pin=self.change_manifest(lambda m:m.update(segment_count=m['segment_count']+1))
        with self.assertRaisesRegex(ValueError,'V2_TOTAL'):self.verify(pin)
    def test_resigned_manifest_wrong_source_pin(self):
        self.archive()
        pin=self.change_manifest(lambda m:m.update(source_receipt_sha256='0'*64))
        with self.assertRaisesRegex(ValueError,'MANIFEST_SCOPE'):self.verify(pin)
    def test_valid_logical_hash_but_split_candidate_rejected(self):
        self.archive()
        p=self.dest/'manifest.json';m=json.loads(p.read_bytes())
        raw=(self.dest/'0001.seg').read_bytes()
        cut=raw.index(b'"candidate_id"')+3
        payloads={}
        index=0
        for file in m['files']:
            new=[]
            for ent in file['segments']:
                b=(self.dest/ent['name']).read_bytes()
                parts=(b[:cut],b[cut:]) if ent['name']=='0001.seg' else (b,)
                for data in parts:
                    name=v2._segment_name(index)
                    payloads[name]=data
                    new.append({'ordinal':index,'name':name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
                    index+=1
            file['segments']=new
        for name,data in payloads.items():
            f=self.dest/name;f.write_bytes(data);f.chmod(0o600)
        m['segment_count']=index
        p.write_bytes(v2.safe._dump(m).encode())
        with self.assertRaisesRegex(ValueError,'ROW_SEGMENT_ALIGNMENT'):
            self.verify(hashlib.sha256(p.read_bytes()).hexdigest())
    def test_resigned_overall_sha(self):
        self.archive()
        pin=self.change_manifest(lambda m:m.update(overall_logical_sha256='0'*64))
        with self.assertRaisesRegex(ValueError,'V2_OVERALL_SHA'):self.verify(pin)
    def test_partial_sink_rejected(self):
        r=self.archive()
        with self.assertRaisesRegex(ValueError,'SINK_NOT_DRAINED'):
            v2.restore_to(self.dest,manifest_sha256=r['manifest_sha256'],source_receipt_sha256=self.pin,sink=lambda name,chunks:next(chunks))
    def test_actual_sigkill_fresh_process_resume(self):
        code = """
from pathlib import Path
import os,signal,sys
from src.research_simplified import hybrid_phase_segmented_archive_v2 as v2
original=v2._write
count=0
def interrupted(path,data):
    global count
    count+=1
    if count==2:
        original(path,data[:7])
        os.kill(os.getpid(),signal.SIGKILL)
    original(path,data)
v2._write=interrupted
v2.archive(Path(sys.argv[1]),Path(sys.argv[2]),source_receipt_sha256=sys.argv[3])
"""
        args=[str(self.src),str(self.dest),self.pin]
        child=subprocess.run([sys.executable,'-B','-c',code,*args],capture_output=True,timeout=15)
        self.assertEqual(child.returncode,-signal.SIGKILL)
        stage=self.dest.with_name(self.dest.name+'.partial')
        self.assertTrue((stage/'0000.seg').is_file())
        self.assertTrue((stage/'0001.tmp').is_file())
        self.assertFalse(self.dest.exists())
        with self.assertRaisesRegex(ValueError,'UNCOMMITTED_STAGE'):
            v2.verify(stage,manifest_sha256='0'*64,source_receipt_sha256=self.pin)
        resume="""
import json,sys
from pathlib import Path
from src.research_simplified import hybrid_phase_segmented_archive_v2 as v2
r=v2.archive(Path(sys.argv[1]),Path(sys.argv[2]),source_receipt_sha256=sys.argv[3])
print(json.dumps({'manifest_sha256':r['manifest_sha256'],'candidate_count':r['candidate_count']}))
"""
        child=subprocess.run([sys.executable,'-B','-c',resume,*args],capture_output=True,timeout=15,check=True)
        r=json.loads(child.stdout)
        self.assertEqual(r['candidate_count'],2)
        self.assertFalse(stage.exists())
        self.verify(r['manifest_sha256'])
        before={p.name:p.stat().st_mtime_ns for p in self.dest.iterdir()}
        subprocess.run([sys.executable,'-B','-c',resume,*args],capture_output=True,timeout=15,check=True)
        self.assertEqual(before,{p.name:p.stat().st_mtime_ns for p in self.dest.iterdir()})
    def test_interruption_resume(self):
        real=v2._write
        n=0
        def interrupted(p,data):
            nonlocal n
            n+=1
            if n==2:
                real(p,data[:7]);raise RuntimeError('synthetic interrupt')
            real(p,data)
        with patch.object(v2,'_write',side_effect=interrupted):
            with self.assertRaisesRegex(RuntimeError,'interrupt'):self.archive()
        self.assertFalse(self.dest.exists())
        self.assertTrue(self.dest.with_name(self.dest.name+'.partial').exists())
        with self.assertRaisesRegex(ValueError,'UNCOMMITTED_STAGE'):
            v2.verify(self.dest.with_name(self.dest.name+'.partial'),manifest_sha256='0'*64,source_receipt_sha256=self.pin)
        self.assertGreater(self.archive()['candidate_count'],0)
        self.assertTrue(self.dest.exists())
        self.assertFalse(self.dest.with_name(self.dest.name+'.partial').exists())
