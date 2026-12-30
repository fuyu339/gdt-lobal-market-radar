"""Private paired-report archive, synthetic default; explicit private actual lane.

Separate local API, no remote transport. Physical segments
default to uncompressed; optional independent zlib segments retain the same logical bytes.
"""
from contextlib import contextmanager
from hashlib import sha256
import fcntl
import io
import os
from pathlib import Path
import stat
import zlib

from . import hybrid_phase_archive as phase
from . import hybrid_report_archive as safe
from . import hybrid_private_report as base
from . import hybrid_stage_score_v12 as v12

R = safe._require
SEGMENT = 8 * 1024 * 1024
MAX_COUNT = 512
TOTAL = 4 * 1024**3
META = 64 * 1024 * 1024  # bounded logical non-candidate metadata, review only
FILES = ('receipt.json', *phase.FILES)
SCHEMA = 'GDT_PRIVATE_PAIRED_SEGMENTS_V2_OFFLINE_SYNTHETIC'
PRIVATE_SCHEMA = 'GDT_PRIVATE_PAIRED_SEGMENTS_V2_PRIVATE_CURRENT'

def _lane(synthetic):
    R(type(synthetic) is bool, 'V2_EXPLICIT_LANE')
    return safe.SYNTH if synthetic else safe.PRIVATE

def _schema(synthetic):
    return SCHEMA if synthetic else PRIVATE_SCHEMA
START = b'  "pair_rows": [\n'
EMPTY = b'  "pair_rows": [],\n'
CLOSE = b'  ],\n'


def _pin(value):
    R(type(value) is str and safe.HEX.fullmatch(value), 'V2_PIN_REQUIRED')


def _sync(p):
    fd = os.open(p, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write(p, data):
    R(len(data) <= SEGMENT, 'V2_PHYSICAL_CAP')
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


@contextmanager
def _source(p):
    fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as f:
        s = os.fstat(f.fileno())
        R(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid()
          and stat.S_IMODE(s.st_mode) == 0o600 and s.st_nlink == 1
          and 0 < s.st_size <= TOTAL, 'V2_SOURCE_ARTIFACT')
        yield f
        k = lambda x: (x.st_dev, x.st_ino, x.st_size, x.st_mtime_ns, x.st_ctime_ns,
                       x.st_uid, x.st_mode, x.st_nlink)
        R(f.tell() == s.st_size and k(s) == k(os.fstat(f.fileno())) == k(p.lstat()),
          'V2_SOURCE_CHANGED')


def _units(f):
    """Writer's exact pretty-JSON framing; no candidate is split."""
    seen = False
    in_rows = False
    row = None
    final_row = False
    while line := f.readline(SEGMENT + 1):
        R(len(line) <= SEGMENT, 'V2_LINE_CAP')
        if in_rows:
            if row is None:
                if line == CLOSE:
                    R(final_row, 'V2_ROW_FRAMING')
                    in_rows = False
                    yield line, None
                    continue
                R(not final_row and line == b'    {\n', 'V2_ROW_FRAMING')
                row = bytearray(line)
            else:
                row.extend(line)
                R(len(row) <= SEGMENT, 'V2_CANDIDATE_CAP')
                if line in (b'    },\n', b'    }\n'):
                    raw = bytes(row)
                    value = safe._load(raw.rstrip().removesuffix(b','))
                    R(type(value) is dict, 'V2_ROW_TYPE')
                    final_row = line == b'    }\n'
                    yield raw, value
                    row = None
        else:
            if line in (START, EMPTY):
                R(not seen, 'V2_DUPLICATE_PAIR_ROWS')
                seen = True
                in_rows = line == START
            yield line, None
    R(seen and not in_rows and row is None, 'V2_ROW_INCOMPLETE')


def _chunks(f, name):
    if name != 'paired-report.json':
        while data := f.read(SEGMENT):
            yield data
    else:
        buf = bytearray()
        for unit, _ in _units(f):
            if len(buf) + len(unit) > SEGMENT:
                yield bytes(buf)
                buf.clear()
            buf.extend(unit)
        if buf:
            yield bytes(buf)


def _receipt(raw, pin, synthetic=True):
    _pin(pin)
    R(sha256(raw).hexdigest() == pin, 'V2_SOURCE_RECEIPT_PIN')
    r = safe._load(raw)
    R(r['schema'] == 'GDT_STAGE_PAIRED_REPORT_RECEIPT_V1'
      and r['status'] == 'COMPLETE_PRIVATE_REPORT_WRITE'
      and r['lane'] == _lane(synthetic) and r['M5'] == 'LOCKED'
      and r['publication'] == 'BLOCKED_PRIVATE_ONLY'
      and set(r['file_sha256']) == set(phase.FILES), 'V2_RECEIPT_SCOPE')
    for v in r['file_sha256'].values():
        _pin(v)
    return r


def _segment_name(i):
    return f'{i:04d}.seg'


def _physical(entry):
    # Old V2 entries have exactly the original four fields. Compressed entries
    # carry both stored and original hashes/lengths; do not infer encoding.
    base_keys={'ordinal','name','bytes','sha256'}
    if set(entry)==base_keys:return entry['bytes'],entry['sha256'],False
    R(set(entry)==base_keys|{'encoding','stored_bytes','stored_sha256'}
      and entry['encoding']=='zlib' and type(entry['stored_bytes']) is int
      and 0<entry['stored_bytes']<entry['bytes']<=SEGMENT,'V2_SEGMENT_ENCODING')
    _pin(entry['stored_sha256'])
    return entry['stored_bytes'],entry['stored_sha256'],True


def _read_segment(root, entry):
    data = safe._file(root / entry['name'])
    n,h,compressed=_physical(entry)
    R(0 < len(data) == n <= SEGMENT and sha256(data).hexdigest() == h, 'V2_SEGMENT_HASH_SIZE')
    if compressed:
        # A segment can never decompress above its independently declared
        # logical size (at most 8MiB). Reject trailing/multiple streams.
        try:
            dec=zlib.decompressobj()
            data=dec.decompress(data,entry['bytes']+1)
            R(dec.eof and not dec.unused_data and not dec.unconsumed_tail,'V2_COMPRESSED_STREAM')
        except zlib.error as exc:
            raise ValueError('V2_COMPRESSED_STREAM') from exc
    R(len(data)==entry['bytes'] and sha256(data).hexdigest()==entry['sha256'],'V2_SEGMENT_HASH_SIZE')
    return data


def _overall(files):
    # Domain-separated canonical ordered original file names, byte lengths
    # and exact content SHA256. Distinguishes concatenation boundaries.
    return safe._hash(['GDT_V2_LOGICAL_ORIGINAL_FILE_SET',
                       [[f['file'], f['bytes'], f['sha256']] for f in files]])


def _manifest(root, pin, receipt_pin, synthetic=True):
    _pin(pin)
    _pin(receipt_pin)
    raw = safe._file(root / 'manifest.json')
    R(len(raw) <= SEGMENT and sha256(raw).hexdigest() == pin, 'V2_MANIFEST_PIN')
    m = safe._load(raw)
    R(m['schema'] == _schema(synthetic) and m['lane'] == _lane(synthetic) and m['M5'] == 'LOCKED'
      and m['publication'] == 'BLOCKED_PRIVATE_ONLY' and m['source_receipt_sha256'] == receipt_pin
      and m['actual_0830'] == 'NOT_RUN' and tuple(x['file'] for x in m['files']) == FILES,
      'V2_MANIFEST_SCOPE')
    count = total = 0
    for file in m['files']:
        _pin(file['sha256'])
        size = 0
        R(file['segments'], 'V2_SEGMENT_COUNT')
        for e in file['segments']:
            R(type(e['ordinal']) is int and e['ordinal'] == count
              and e['name'] == _segment_name(count)
              and type(e['bytes']) is int and 0 < e['bytes'] <= SEGMENT,
              'V2_SEGMENT_ORDER')
            _pin(e['sha256']);_physical(e)
            count += 1
            size += e['bytes']
            R(count <= MAX_COUNT, 'V2_SEGMENT_COUNT')
        R(type(file['bytes']) is int and size == file['bytes'], 'V2_FILE_SIZE')
        total += size
    R(count == m['segment_count'] and total == m['total_bytes'] <= TOTAL, 'V2_TOTAL')
    R(m['overall_logical_sha256'] == _overall(m['files']), 'V2_OVERALL_SHA')
    R(set(x.name for x in root.iterdir()) ==
      {'manifest.json', *(_segment_name(i) for i in range(count))}, 'V2_DIRECTORY_SET')
    return m


def _stream(root, file):
    h = sha256()
    size = 0
    for e in file['segments']:
        data = _read_segment(root, e)
        h.update(data)
        size += len(data)
        yield data
    R(h.hexdigest() == file['sha256'] and size == file['bytes'], 'V2_LOGICAL_HASH')


class _Reader(io.RawIOBase):
    def __init__(self, chunks):
        self.chunks = iter(chunks)
        self.pending = memoryview(b'')

    def readable(self):
        return True

    def readinto(self, buf):
        if not self.pending:
            self.pending = memoryview(next(self.chunks, b''))
        n = min(len(buf), len(self.pending))
        buf[:n] = self.pending[:n]
        self.pending = self.pending[n:]
        return n


def _report(root, file, agg, synthetic=True):
    # Metadata bounded independently; candidate rows streamed as individual
    # verified exact records. Keep only score/event metadata, never raw details.
    metadata = bytearray()
    events = {}
    canonical_buf = bytearray()
    entries = iter(file['segments'])
    def check_segment():
        e = next(entries, None)
        R(e is not None and len(canonical_buf) == e['bytes'] and sha256(canonical_buf).hexdigest() == e['sha256'], 'V2_ROW_SEGMENT_ALIGNMENT')
        canonical_buf.clear()
    with io.BufferedReader(_Reader(_stream(root, file))) as f:
        for raw, row in _units(f):
            if len(canonical_buf) + len(raw) > SEGMENT:
                check_segment()
            canonical_buf.extend(raw)
            if row is None:
                if raw == START:
                    raw = EMPTY
                elif raw == CLOSE and metadata.endswith(EMPTY):
                    continue
                metadata.extend(raw)
                R(len(metadata) <= META, 'V2_METADATA_CAP')
                continue
            eid = (row['asset'], row['candidate_id'])
            R(eid not in events, 'V2_DUPLICATE_CANDIDATE')
            detail = row['detail']
            identity = ('candidate_id','physical_id','structure_id','snapshot_id','strategy','direction','phase')
            R(all(type(row[x]) is str and row[x] for x in identity) and row['strategy'] in base.METHODS
              and row['direction'] in ('long','short') and detail.get('formal_trade_eligible') is None
              and detail.get('actual_order') is False and all(detail[x] == row[x] for x in identity),
              'V2_EVENT_BINDING')
            scores = {m: phase._score(row, m) for m in phase.MODELS}
            n = row['new']
            if n is not None:
                R(n['version'] == v12.VERSION and n['definition_sha256'] == v12.DEFINITION_SHA256
                  and n['formal_trade_eligible'] is None and n['actual_order'] is False
                  and all(n[x] == row[x] for x in identity) and all(scores.values()), 'V2_SCORE_BINDING')
            else:
                R(scores['v1_0'] is None and scores['v1_1'] is None, 'V2_PARTIAL_SCORE')
            events[eid] = {x: row[x] for x in ('asset','pool','period','candidate_id','strategy','direction',
                                                'source','actual_capture_at','last_market_label')}
            events[eid]['scores'] = scores
    if canonical_buf:
        check_segment()
    R(next(entries, None) is None, 'V2_ROW_SEGMENT_ALIGNMENT')
    d = safe._load(metadata)
    R(d['schema'] == 'GDT_STAGE_PAIRED_PRIVATE_REPORT_V1_2' and d['lane'] == _lane(synthetic)
      and d['M5'] == 'LOCKED' and d['publication'] == 'BLOCKED_PRIVATE_ONLY'
      and d['stage_score_definition'] == [v12.VERSION, v12.DEFINITION_SHA256]
      and d['safe_summary'] == agg and agg['schema'] == 'GDT_STAGE_PAIRED_SAFE_SUMMARY_V1_2'
      and agg['stage_score_version'] == v12.VERSION
      and agg['selected_model_definition_sha256'] == v12.DEFINITION_SHA256
      and agg['rank_model'] == 'new' and agg['formal_trade_qualification'] is None
      and agg['actual_0830'] == 'NOT_RUN' and agg['new_provider_requests'] == 0,
      'V2_REPORT_SCOPE')
    report_clock = safe._clock(d['generated_at_utc'])
    scopes = {}
    for c in d['coverage']:
        key = (c['instrument_id'], c['period'])
        R(key not in scopes and c['period'] in base.PERIODS and c['pool'] in ('global','etf')
          and set(c['strategy_status']) == set(base.METHODS)
          and all(v in phase.STATUSES for v in c['strategy_status'].values()), 'V2_COVERAGE')
        cap = c.get('actual_capture_at')
        if cap is not None:
            R(not synthetic and safe._clock(cap) <= report_clock, 'V2_CAPTURE_CLOCK')
        if not synthetic and 'COMPUTED' in c['strategy_status'].values():
            R(cap is not None and c.get('last_market_label') is not None and c.get('source')
              and type(c.get('source_frame_sha256')) is str
              and safe.HEX.fullmatch(c['source_frame_sha256']), 'V2_SOURCE_BINDING')
        scopes[key] = c
    for e in events.values():
        c = scopes[(e['asset'], e['period'])]
        R(c['strategy_status'][e['strategy']] == 'COMPUTED' and c['pool'] == e['pool']
          and all(c.get(x) == e[x] for x in ('source','actual_capture_at','last_market_label')),
          'V2_EVENT_SCOPE')
    R(len(events) == agg['total_candidate_count']
      and sum(e['scores']['new'] is not None for e in events.values()) == agg['total_paired_count'],
      'V2_EVENT_COUNT')
    R(set(d['boards']) == set(phase.MODELS), 'V2_BOARD_MODELS')
    for m in phase.MODELS:
        R(set(d['boards'][m]) == {'global','etf'}, 'V2_BOARD_POOLS')
        for pool in ('global','etf'):
            byasset = {}
            for e in events.values():
                s = e['scores'][m]
                if e['pool'] == pool and s and s['eligible']:
                    key = (-s['score_lower'], e['candidate_id'])
                    if e['asset'] not in byasset or key < byasset[e['asset']][0]:
                        byasset[e['asset']] = key, e
            expected = sorted((v[1] for v in byasset.values()),
                              key=lambda e: (-e['scores'][m]['score_lower'], e['asset'], e['candidate_id']))[:10]
            actual = d['boards'][m][pool]
            R(len(actual) == len(expected) == agg['displayed_assets_by_model'][m][pool], 'V2_BOARD_COUNT')
            for a,e in zip(actual, expected):
                R(all(a[x] == e[x] for x in ('asset','candidate_id','strategy','direction'))
                  and a['score_lower'] == e['scores'][m]['score_lower'], 'V2_BOARD_ORDER')
    return {'candidate_count':len(events), 'boards':d['boards']}


def _verify(root, *, manifest_sha256, source_receipt_sha256, synthetic=True):
    """Independently verify full manifest, exact source receipt, rows and ranks."""
    p = safe._dir(root)
    m = _manifest(p, manifest_sha256, source_receipt_sha256, synthetic)
    files = {f['file']:f for f in m['files']}
    R(files['receipt.json']['bytes'] <= SEGMENT, 'V2_RECEIPT_SIZE')
    r = _receipt(b''.join(_stream(p, files['receipt.json'])), source_receipt_sha256, synthetic)
    for k,v in r['file_sha256'].items():
        R(files[k]['sha256'] == v, 'V2_ORIGINAL_ARTIFACT_PIN')
    R(files['safe-summary.json']['bytes'] <= META, 'V2_METADATA_CAP')
    agg = safe._load(b''.join(_stream(p, files['safe-summary.json'])))
    for _ in _stream(p, files['paired-report.zh.html']):
        pass
    summary = _report(p, files['paired-report.json'], agg, synthetic)
    return {**summary, 'manifest_sha256':manifest_sha256,
            'source_receipt_sha256':source_receipt_sha256, 'segment_count':m['segment_count'],
            'total_bytes':m['total_bytes'], 'overall_logical_sha256':m['overall_logical_sha256'], 'synthetic':synthetic, 'production':'NOT_RUN' if synthetic else 'PRIVATE_ARCHIVE_VERIFIED_ONLY'}


def verify(root, *, manifest_sha256, source_receipt_sha256, synthetic=True):
    R(not Path(root).name.endswith('.partial'), 'V2_UNCOMMITTED_STAGE')
    return _verify(root, manifest_sha256=manifest_sha256, source_receipt_sha256=source_receipt_sha256, synthetic=synthetic)


def restore_to(root, *, manifest_sha256, source_receipt_sha256, sink, synthetic=True):
    """Verify complete archive first; stream all exact logical files to a
    caller-owned sink(name, chunks). No oversized physical restore files here.
    Sink must drain iterator and independently check original logical SHA.
    """
    result = verify(root, manifest_sha256=manifest_sha256, source_receipt_sha256=source_receipt_sha256, synthetic=synthetic)
    p = safe._dir(root)
    m = _manifest(p, manifest_sha256, source_receipt_sha256, synthetic)
    for file in m['files']:
        completed = False
        def tracked():
            nonlocal completed
            yield from _stream(p, file)
            completed = True
        stream = tracked()
        sink(file['file'], stream)
        R(completed, 'V2_SINK_NOT_DRAINED')
    return result


def archive(source, destination, *, source_receipt_sha256, synthetic=True, compress=False):
    """Resumable local staging, source pin required; private actual lane is explicit.
    Stage cannot be consumed as a committed output by this API.
    """
    R(type(compress) is bool,'V2_COMPRESSION_OPTION')
    src = safe._dir(source)
    dest = Path(destination)
    parent = safe._dir(dest.parent)
    R(dest.parent == parent and dest.name not in ('','.', '..') and dest != src
      and not dest.name.endswith('.partial'), 'V2_OUTPUT_PATH')
    r = _receipt(safe._file(src/'receipt.json'), source_receipt_sha256, synthetic)
    stage = dest.with_name(dest.name + '.partial')
    lock = dest.with_name(dest.name + '.lock')
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        s = os.fstat(fd)
        R(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid()
          and stat.S_IMODE(s.st_mode) == 0o600 and s.st_nlink == 1, 'V2_LOCK_MODE')
        fcntl.flock(fd, fcntl.LOCK_EX)
        if dest.exists():
            R(not stage.exists(), 'V2_AMBIGUOUS_STAGE')
            p = safe._dir(dest)
            pin = sha256(safe._file(p/'manifest.json')).hexdigest()
            return verify(p, manifest_sha256=pin, source_receipt_sha256=source_receipt_sha256, synthetic=synthetic)
        if not stage.exists():
            stage.mkdir(mode=0o700)
            _sync(parent)
        safe._dir(stage)
        count = total = 0
        files = []
        for name in FILES:
            h = sha256()
            size = 0
            segments = []
            with _source(src/name) as f:
                for data in _chunks(f, name):
                    R(count < MAX_COUNT and total + len(data) <= TOTAL, 'V2_TOTAL_CAP')
                    entry = {'ordinal':count,'name':_segment_name(count),'bytes':len(data),
                             'sha256':sha256(data).hexdigest()}
                    physical=data
                    if compress:
                        encoded=zlib.compress(data,level=3)
                        if len(encoded)<len(data):
                            physical=encoded
                            entry.update(encoding='zlib',stored_bytes=len(physical),stored_sha256=sha256(physical).hexdigest())
                    p = stage / entry['name']
                    if p.exists():
                        R(_read_segment(stage, entry) == data, 'V2_RESUME_MISMATCH')
                    else:
                        # Publish a segment atomically only after durable write.
                        tmp = p.with_suffix('.tmp')
                        if tmp.exists():
                            # Interrupted transient file is not evidence. Check
                            # private path attributes before discarding only it.
                            s = tmp.lstat()
                            R(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid()
                              and stat.S_IMODE(s.st_mode) == 0o600 and s.st_nlink == 1, 'V2_TEMP_MODE')
                            tmp.unlink()
                        _write(tmp, physical)
                        os.rename(tmp,p)
                        _sync(stage)
                    h.update(data)
                    size += len(data)
                    total += len(data)
                    count += 1
                    segments.append(entry)
            digest = h.hexdigest()
            R(digest == (source_receipt_sha256 if name == 'receipt.json' else r['file_sha256'][name]),
              'V2_SOURCE_ARTIFACT_PIN')
            files.append({'file':name,'bytes':size,'sha256':digest,'segments':segments})
        manifest = {'schema':_schema(synthetic),'lane':_lane(synthetic),'publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED',
                    'actual_0830':'NOT_RUN','source_receipt_sha256':source_receipt_sha256,
                    'segment_count':count,'total_bytes':total,'files':files,
                    'overall_logical_sha256':_overall(files)}
        raw = safe._dump(manifest).encode()
        pin = sha256(raw).hexdigest()
        p = stage/'manifest.json'
        if p.exists():
            R(safe._file(p) == raw, 'V2_RESUME_MANIFEST')
        else:
            tmp = stage/'manifest.tmp'
            if tmp.exists():
                s = tmp.lstat()
                R(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid()
                  and stat.S_IMODE(s.st_mode) == 0o600 and s.st_nlink == 1, 'V2_TEMP_MODE')
                tmp.unlink()
            _write(tmp, raw)
            os.rename(tmp,p)
            _sync(stage)
        result = _verify(stage, manifest_sha256=pin, source_receipt_sha256=source_receipt_sha256, synthetic=synthetic)
        os.rename(stage,dest)
        _sync(parent)
        return result
    finally:
        os.close(fd)

def verified_files(root, *, manifest_sha256, source_receipt_sha256, synthetic=True):
    """Return exact local manifest+segment paths and pins after full verification.
    Caller may use only authorized private storage and must recheck bytes
    against these pins on transport/readback. No external calls here.
    """
    verify(root, manifest_sha256=manifest_sha256, source_receipt_sha256=source_receipt_sha256, synthetic=synthetic)
    p = safe._dir(root)
    m = _manifest(p, manifest_sha256, source_receipt_sha256, synthetic)
    return [{'path':p/'manifest.json','sha256':manifest_sha256,
             'bytes':(p/'manifest.json').stat().st_size}] + [
        {'path':p/e['name'],'sha256':_physical(e)[1],'bytes':_physical(e)[0]}
        for f in m['files'] for e in f['segments']]
