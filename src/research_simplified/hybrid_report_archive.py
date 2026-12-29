"""Append-only private index of verified report artifacts; no scan or publication.

Receipt and actual artifact hashes must match. The index stores no OHLC or
candidate price levels, creates no new source entitlement, never infers event
continuity across captures, and never uses old reports as current data.
"""
from contextlib import closing
from datetime import datetime,timezone
from hashlib import sha256
import json,os,re,sqlite3,stat
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
DB='report-index.sqlite'
MAX_BYTES=16*1024*1024
HEX=re.compile('[0-9a-f]{64}')
PRIVATE='PRIVATE_CURRENT_PRODUCT'
SYNTH='SYNTHETIC_ONLY'


def _require(ok,reason):
    if not ok:raise ValueError(reason)


def _dump(v):
    return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)


def _hash(v):
    return sha256(_dump(v).encode()).hexdigest()


def _clock(v):
    t=datetime.fromisoformat(v)
    _require(t.tzinfo is not None and t<=datetime.now(timezone.utc),'ARCHIVE_CLOCK')
    return t.astimezone(timezone.utc).isoformat()


def _dir(p):
    p=Path(p)
    _require(p.is_absolute() and p.resolve()==p and ROOT not in (p,*p.parents),'ARCHIVE_PRIVATE_PATH')
    s=p.lstat()
    _require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o700,'ARCHIVE_PRIVATE_DIRECTORY')
    return p


def _file(p):
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        s=os.fstat(f.fileno())
        _require(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o600 and s.st_nlink==1 and s.st_size<=MAX_BYTES,'ARCHIVE_PRIVATE_ARTIFACT')
        data=f.read(MAX_BYTES+1);after=os.fstat(f.fileno())
        _require(len(data)==s.st_size and s.st_mtime_ns==after.st_mtime_ns and s.st_size==after.st_size,'ARCHIVE_ARTIFACT_CHANGED')
    return data


def _stream_sha(p,*,cap,expected_size=None):
    """Bounded exact on-disk SHA; callers pin an existing cap or exact length."""
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        before=os.fstat(f.fileno())
        _require(stat.S_ISREG(before.st_mode) and before.st_uid==os.getuid()
                 and stat.S_IMODE(before.st_mode)==0o600 and before.st_nlink==1
                 and before.st_size<=cap and (expected_size is None or before.st_size==expected_size),'ARCHIVE_PRIVATE_ARTIFACT')
        h=sha256();total=0
        while True:
            block=f.read(256*1024)
            if not block:break
            total+=len(block)
            _require(total<=before.st_size,'ARCHIVE_ARTIFACT_CHANGED')
            h.update(block)
        after=os.fstat(f.fileno())
        named=Path(p).lstat()
        _require(total==before.st_size==after.st_size and
                 before.st_mtime_ns==after.st_mtime_ns and before.st_ctime_ns==after.st_ctime_ns
                 and (named.st_dev,named.st_ino,named.st_size,named.st_mtime_ns,named.st_ctime_ns)
                    ==(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)
                 and stat.S_ISREG(named.st_mode) and named.st_uid==os.getuid()
                 and stat.S_IMODE(named.st_mode)==0o600 and named.st_nlink==1,
                 'ARCHIVE_ARTIFACT_CHANGED')
    return h.hexdigest()


def _hash_file(p):
    """Archive verification always retains the existing per-artifact cap."""
    return _stream_sha(p,cap=MAX_BYTES)


def _hash_written_file(p,expected_size):
    """Writer-only exact-length readback, not archive admission."""
    _require(type(expected_size)is int and expected_size>=0,'ARCHIVE_WRITER_EXPECTED_SIZE')
    return _stream_sha(p,cap=expected_size,expected_size=expected_size)


def _unique(pairs):
    d={}
    for k,v in pairs:
        _require(k not in d,'ARCHIVE_DUPLICATE_JSON_KEY')
        d[k]=v
    return d


def _load(b):
    return json.loads(b,object_pairs_hook=_unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('ARCHIVE_JSON_CONSTANT')))


def _paths(report_dir,index_root):
    idx=_dir(index_root);runtime=_dir(idx.parent)
    _require(idx.name=='data','ARCHIVE_INDEX_DATA_DIRECTORY')
    reports=_dir(runtime/'reports')
    p=_dir(report_dir)
    _require(p.parent==reports,'ARCHIVE_REPORT_OUTSIDE_RUNTIME')
    return p,idx


def _verify(p,*,synthetic,expected_receipt=None,expected_receipt_sha256=None):
    lane=SYNTH if synthetic else PRIVATE
    rb=_file(p/'receipt.json')
    if expected_receipt_sha256 is not None:
        _require(sha256(rb).hexdigest()==expected_receipt_sha256,'ARCHIVE_RECOVERY_PIN_MISMATCH')
    r=_load(rb)
    _require(r['schema']=='GDT_HYBRID_PRIVATE_REPORT_RECEIPT_V1' and r['status']=='COMPLETE_PRIVATE_REPORT_WRITE'
             and r['lane']==lane and r['publication']=='BLOCKED_PRIVATE_ONLY' and r['M5']=='LOCKED'
             and r['actual_0830']=='NOT_RUN','ARCHIVE_RECEIPT_SCOPE')
    if expected_receipt is not None:_require(expected_receipt==r,'ARCHIVE_EXPECTED_RECEIPT')
    _require(set(r['file_sha256'])=={'report.json','report.zh.html'},'ARCHIVE_RECEIPT_FILES')
    jb=_file(p/'report.json');hb=_file(p/'report.zh.html')
    _require(sha256(jb).hexdigest()==r['file_sha256']['report.json'] and sha256(hb).hexdigest()==r['file_sha256']['report.zh.html'],'ARCHIVE_ARTIFACT_SHA')
    d=_load(jb)
    _require(d['schema']=='GDT_HYBRID_PRIVATE_REPORT_V1' and d['lane']==lane and d['M5']=='LOCKED'
             and d['publication']=='BLOCKED_PRIVATE_ONLY' and d['actual_0830']=='NOT_RUN'
             and d['formal_trade_qualification'] is None,'ARCHIVE_REPORT_SCOPE')
    _require(type(d['report_writer_sha256']) is str and HEX.fullmatch(d['report_writer_sha256']),'ARCHIVE_REPORT_VERSION')
    report_clock=_clock(d['report_generated_at_utc'])
    coverage=[];keys=set();scope_map={}
    for c in d['coverage']:
        key=(c['instrument_id'],c['period'])
        _require(key not in keys,'ARCHIVE_COVERAGE_DUPLICATE');keys.add(key)
        cap=c.get('actual_capture_at')
        if cap is not None:_require(not synthetic and _clock(cap)<=report_clock,'ARCHIVE_CAPTURE_CLOCK')
        scope_map[key]=c
        coverage.append({k:c.get(k) for k in ('instrument_id','period','pool','source','actual_capture_at','last_market_label','source_frame_sha256','strategy_status','scope_reason')})
    events=[];eids=set()
    for event in d['opportunity_event_index']:
        _require(event['cross_capture_identity']=='UNKNOWN_NOT_LINKED','ARCHIVE_EVENT_IDENTITY')
        key=(event['instrument_id'],event['candidate_id'])
        _require(key not in eids and (event['instrument_id'],event['period']) in keys,'ARCHIVE_EVENT_SCOPE');eids.add(key)
        # Whitelist metadata only; no price levels, raw response or secret.
        copy={k:event.get(k) for k in ('instrument_id','pool','period','candidate_id','physical_id','structure_id','snapshot_id',
                'strategy','direction','phase','score_lower','score_upper','threshold','eligible','actual_capture_at','last_market_label','hard_blocked','cross_capture_identity')}
        bound=scope_map[(copy['instrument_id'],copy['period'])]
        _require(copy['pool']==bound['pool'] and copy['actual_capture_at']==bound['actual_capture_at']
                 and copy['last_market_label']==bound['last_market_label'] and bound['strategy_status'][copy['strategy']]=='COMPUTED','ARCHIVE_EVENT_CAPTURE_BINDING')
        cap=copy['actual_capture_at']
        if cap is not None:_require(not synthetic and _clock(cap)<=report_clock,'ARCHIVE_EVENT_CLOCK')
        events.append(copy)
    _require(len(events)==d['candidate_count'],'ARCHIVE_EVENT_COUNT')
    # Independent snapshot key enables same report identity conflict detection.
    scope_key=[{k:x[k] for k in ('instrument_id','period','actual_capture_at','last_market_label','source_frame_sha256')} for x in coverage]
    scope_key.sort(key=lambda x:(x['instrument_id'],x['period']))
    report_id=_hash([lane,report_clock,scope_key])
    meta={'report_id':report_id,'lane':lane,'report_clock_utc':report_clock,'report_writer_sha256':d['report_writer_sha256'],
          'receipt_sha256':sha256(rb).hexdigest(),'json_sha256':sha256(jb).hexdigest(),'html_sha256':sha256(hb).hexdigest(),
          'relative_report_directory':p.name,'pool_status':d['pool_status'],'coverage':coverage,'event_count':len(events),
          'publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED'}
    return meta,events


def _db(idx,synthetic,*,write):
    file=idx/DB
    if not file.exists():
        if not write:return None
        os.close(os.open(file,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600))
    s=file.lstat()
    _require(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o600 and s.st_nlink==1,'ARCHIVE_DATABASE_MODE')
    c=sqlite3.connect(file if write else file.as_uri()+'?mode=ro',uri=not write,timeout=5)
    try:
        c.execute('PRAGMA trusted_schema=OFF');c.execute('PRAGMA foreign_keys=ON')
        if write:
            c.execute('PRAGMA journal_mode=DELETE');c.execute('PRAGMA synchronous=FULL')
            c.executescript('''
            CREATE TABLE IF NOT EXISTS identity(k TEXT PRIMARY KEY,v TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reports(report_id TEXT PRIMARY KEY, metadata_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events(report_id TEXT NOT NULL REFERENCES reports(report_id),instrument_id TEXT NOT NULL,candidate_id TEXT NOT NULL,event_json TEXT NOT NULL,PRIMARY KEY(report_id,instrument_id,candidate_id));
            ''')
        identity={'schema':'GDT_HYBRID_PRIVATE_ARCHIVE_V1','lane':SYNTH if synthetic else PRIVATE}
        old=dict(c.execute('SELECT k,v FROM identity'))
        if not old and write:
            with c:c.executemany('INSERT INTO identity VALUES(?,?)',identity.items())
        else:_require(old==identity,'ARCHIVE_DATABASE_LANE')
        _require(c.execute('PRAGMA quick_check').fetchone()==('ok',),'ARCHIVE_DATABASE_INTEGRITY')
        return c
    except BaseException:c.close();raise


def index(report_dir,index_root,*,expected_receipt,synthetic=False,expected_receipt_sha256=None):
    """Same-process post-write API. Actual call binds writer's in-memory receipt."""
    p,idx=_paths(report_dir,index_root)
    _require(expected_receipt is not None,'ARCHIVE_EXPECTED_RECEIPT_REQUIRED')
    meta,events=_verify(p,synthetic=synthetic,expected_receipt=expected_receipt,
                        expected_receipt_sha256=expected_receipt_sha256)
    rid=meta['report_id']
    with closing(_db(idx,synthetic,write=True)) as db:
        with db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT metadata_json FROM reports WHERE report_id=?',(rid,)).fetchone()
            if old:
                # Exact duplicate only, including exact artifact bytes & event set.
                expected={**meta}
                # A copied identical artifact under a different name isn't a
                # conflicting report; keep the original archive directory.
                expected['relative_report_directory']=json.loads(old[0])['relative_report_directory']
                existing=db.execute('SELECT event_json FROM events WHERE report_id=? ORDER BY instrument_id,candidate_id',(rid,)).fetchall()
                _require(json.loads(old[0])==expected and [json.loads(x[0]) for x in existing]==sorted(events,key=lambda x:(x['instrument_id'],x['candidate_id'])),'ARCHIVE_REPORT_ID_CONFLICT')
                status='EXACT_DUPLICATE_NOOP'
            else:
                db.execute('INSERT INTO reports VALUES(?,?)',(rid,_dump(meta)))
                db.executemany('INSERT INTO events VALUES(?,?,?,?)',[(rid,x['instrument_id'],x['candidate_id'],_dump(x)) for x in events])
                status='APPEND_PRIVATE_ARCHIVE_INDEXED'
            # An artifact may have changed while waiting for the database writer.
            # Revalidate exact receipt and content before committing index rows.
            _require(_verify(p,synthetic=synthetic,expected_receipt=expected_receipt,
                             expected_receipt_sha256=meta['receipt_sha256'])==(meta,events),
                     'ARCHIVE_ARTIFACT_CHANGED_BEFORE_COMMIT')
        _require(db.execute('PRAGMA quick_check').fetchone()==('ok',),'ARCHIVE_DATABASE_INTEGRITY')
    return {'schema':'GDT_HYBRID_PRIVATE_ARCHIVE_RESULT_V1','status':status,'report_id':rid,
            'event_count':len(events),'lane':meta['lane'],'publication':'BLOCKED_PRIVATE_ONLY',
            'cross_capture_identity':'UNKNOWN_NOT_LINKED','M5':'LOCKED'}


def recover(report_dir,index_root,*,expected_receipt_sha256,synthetic=False):
    """Repair an interrupted archive append without recollecting/recalculating.

    Requires the previously retained, trusted receipt SHA, not a hash
    generated from an untrusted orphan artifact. Does not prove that the
    external checkpoint really was durable, or make any report current.
    """
    _require(type(expected_receipt_sha256) is str and HEX.fullmatch(expected_receipt_sha256),
             'ARCHIVE_RECOVERY_PIN_REQUIRED')
    p,idx=_paths(report_dir,index_root)
    raw=_file(p/'receipt.json')
    _require(sha256(raw).hexdigest()==expected_receipt_sha256,'ARCHIVE_RECOVERY_PIN_MISMATCH')
    expected=_load(raw)
    result=index(p,idx,expected_receipt=expected,synthetic=synthetic,
                 expected_receipt_sha256=expected_receipt_sha256)
    return {**result,'recovery_scope':'EXISTING_REPORT_APPEND_ONLY',
            'receipt_sha256':expected_receipt_sha256,
            'current_report_freshness':'NOT_ESTABLISHED','actual_0830':'NOT_RUN',
            'requests':0,'credential_accesses':0,'score_recalculations':0}


def status(index_root,*,synthetic=False):
    p=_dir(index_root);_require(p.name=='data','ARCHIVE_INDEX_DATA_DIRECTORY')
    db=_db(p,synthetic,write=False)
    if db is None:return {'status':'NO_VERIFIED_ARCHIVE_INDEX','report_count':None,'event_count':None}
    with closing(db):
        db.execute('PRAGMA query_only=ON')
        count=db.execute('SELECT count(*) FROM reports').fetchone()[0]
        events=db.execute('SELECT count(*) FROM events').fetchone()[0]
        clocks=[json.loads(v[0])['report_clock_utc'] for v in db.execute('SELECT metadata_json FROM reports')]
    return {'status':'PRIVATE_ARCHIVE_INDEX_READ','report_count':count,'event_count':events,
            'latest_report_clock_utc':max(clocks) if clocks else None,'current_report_freshness':'NOT_ESTABLISHED',
            'publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED'}
