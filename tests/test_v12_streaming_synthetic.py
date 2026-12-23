import datetime as dt,hashlib,io,unittest,zipfile
from src.collectors.streaming_synthetic_v12 import run_synthetic_zip,SyntheticGrant,MEMBER
UTC=dt.timezone.utc
def stamp(s):return dt.datetime.fromisoformat(s.replace('Z','+00:00'))
def archive(lines):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w',zipfile.ZIP_DEFLATED) as z:z.writestr(MEMBER,'timestamp_utc,bid,ask\n'+'\n'.join(lines)+'\n')
    return b.getvalue()
def grant(blob,partition='TRAIN',marker='SYNTHETIC_ONLY'):
    return SyntheticGrant('SYNTHETIC_FIXTURE',hashlib.sha256(blob).hexdigest(),partition,stamp('2000-03-01T00:00:00Z'),stamp('2000-05-01T00:00:00Z'),marker)
class TestStreamingSynthetic(unittest.TestCase):
    def test_incremental_sides_and_dst(self):
        lines=['2000-03-30T21:00:00Z,1,1.2','2000-03-30T22:00:00Z,2,2.2','2000-03-30T22:00:00Z,2,2.2','2000-03-31T01:00:00Z,1.5,1.7','2000-04-02T21:00:00Z,4,4.2','2000-04-02T21:01:00Z,3,3.2']
        blob=archive(lines);a=run_synthetic_zip(blob,grant(blob),batch_size=1);b=run_synthetic_zip(blob,grant(blob),batch_size=3)
        self.assertEqual(a['bars'],b['bars']);self.assertEqual(a['exact_duplicate_rows'],1);self.assertEqual(a['valid_distinct_quotes'],5);self.assertEqual(a['peak_batch_rows'],1)
        self.assertEqual({x['timeframe'] for x in a['bars']},{'MN','W1','D1','H4'})
        bars=[x for x in a['bars'] if x['timeframe']=='D1'];self.assertEqual(bars[-1]['start'],stamp('2000-04-02T21:00:00Z'));self.assertEqual(bars[-1]['bid'],[4,4,3,3]);self.assertEqual([str(v) for v in bars[-1]['ask']],['4.2','4.2','3.2','3.2'])
        self.assertTrue(all(x['formal_eligible'] is False and x['calendar_complete']=='UNVERIFIED' for x in a['bars']))
    def test_conflict_cross_batch_and_invalid_quotes(self):
        for lines,reason in [
            (['2000-04-02T21:00:00Z,1,2','2000-04-02T21:00:00Z,1,3'],'CONFLICTING'),
            (['2000-04-02T21:00:00Z,2,1'],'INVALID_CROSSED'),
            (['2000-04-02T21:01:00Z,1,2','2000-04-02T21:00:00Z,1,2'],'OUT_OF_ORDER')]:
            b=archive(lines)
            with self.assertRaisesRegex(ValueError,reason):run_synthetic_zip(b,grant(b),batch_size=1)
    def test_actual_holdout_and_resource_refused(self):
        b=archive(['2000-04-02T21:00:00Z,1,2','2000-04-02T21:01:00Z,1,2'])
        for p,m in [('HOLDOUT','SYNTHETIC_ONLY'),('TRAIN','ACTUAL')]:
            with self.assertRaises(PermissionError):run_synthetic_zip(b,grant(b,p,m))
        with self.assertRaisesRegex(ValueError,'ROW_COUNT_LIMIT'):run_synthetic_zip(b,grant(b),max_rows=1)
        with self.assertRaisesRegex(ValueError,'OUTPUT_LIMIT'):run_synthetic_zip(b,grant(b),max_bars=1)
        with self.assertRaisesRegex(ValueError,'HASH_MISMATCH'):run_synthetic_zip(b,SyntheticGrant('SYNTHETIC_FIXTURE','bad','TRAIN',stamp('2000-03-01T00:00:00Z'),stamp('2000-05-01T00:00:00Z')))
    def test_partition_boundary_before_price_decoding(self):
        b=archive(['2000-06-01T00:00:00Z,NOT_PRICE,NOT_PRICE'])
        with self.assertRaisesRegex(PermissionError,'PARTITION_BOUNDARY'):run_synthetic_zip(b,grant(b))
    def test_actual_disk_fixture_hash_stream_and_batch(self):
        import pathlib,tempfile
        from src.collectors.streaming_synthetic_v12 import run_synthetic_disk_fixture
        start=stamp('2000-04-02T21:00:00Z');n=5000
        with tempfile.TemporaryDirectory(prefix='gdt-synthetic-v12-') as d:
            root=pathlib.Path(d);p=root/'SYNTHETIC_ONLY.zip'
            with zipfile.ZipFile(p,'w',zipfile.ZIP_DEFLATED) as z,z.open(MEMBER,'w') as f:
                f.write(b'timestamp_utc,bid,ask\n')
                for i in range(n):f.write(f'{(start+dt.timedelta(seconds=i)).isoformat()},1,2\n'.encode())
            h=hashlib.sha256()
            with p.open('rb') as f:
                while (c:=f.read(1024)):h.update(c)
            g=SyntheticGrant('SYNTHETIC_DISK',h.hexdigest(),'VALIDATION',start,start+dt.timedelta(days=1))
            r=run_synthetic_disk_fixture(p,g,fixture_root=root,batch_size=127)
            self.assertEqual(r['valid_distinct_quotes'],n);self.assertEqual(r['peak_batch_rows'],127)
            self.assertEqual(len(r['bars']),4);self.assertTrue(all(x['count']==n for x in r['bars']))
            with self.assertRaises(PermissionError):run_synthetic_disk_fixture(p,g,fixture_root=root.parent)
