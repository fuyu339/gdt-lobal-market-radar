"""Private append-only index of already-issued v1.2 paired reports.

No source/database/API read, no score recalculation, no report regeneration.
Caller must own report rights and supply independently verified exact receipt SHA;
a hash is integrity, not access authority. No external ingestion CLI.
"""
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import os,re,sqlite3,stat
from . import hybrid_report_archive as safe
from . import hybrid_private_report as base
from . import hybrid_stage_score_v12 as v12

DB='phase-report-index.sqlite'
MODELS=('old','v1_0','v1_1','new')
FILES=('paired-report.json','paired-report.zh.html','safe-summary.json')
STATUSES=base.STATUSES
R=safe._require


def _score(row,model):
    obj=row.get(model)
    if obj is None:
        R(model!='old','PHASE_ARCHIVE_OLD_SCORE_MISSING')
        return None
    lo,hi=base._score(obj['score_lower']),base._score(obj['score_upper'])
    blocked=obj['blocked_reasons']
    t=60 if row['strategy'] in ('G5','G6') else 70
    R(lo<=hi and obj['threshold']==t and isinstance(blocked,list) and all(type(v)is str for v in blocked)
      and obj['display_eligible'] is (not blocked and lo>=t),'PHASE_ARCHIVE_SCORE_PARITY')
    return {'score_lower':lo,'score_upper':hi,'threshold':t,'eligible':obj['display_eligible'],'blocked':bool(blocked)}


def _verify(report_dir,expected_receipt_sha256,synthetic):
    p=safe._dir(report_dir)
    lane=safe.SYNTH if synthetic else safe.PRIVATE
    R(type(expected_receipt_sha256)is str and safe.HEX.fullmatch(expected_receipt_sha256),'PHASE_ARCHIVE_RECEIPT_PIN')
    rb=safe._file(p/'receipt.json');R(sha256(rb).hexdigest()==expected_receipt_sha256,'PHASE_ARCHIVE_RECEIPT_SHA')
    r=safe._load(rb)
    R(r['schema']=='GDT_STAGE_PAIRED_REPORT_RECEIPT_V1' and r['status']=='COMPLETE_PRIVATE_REPORT_WRITE'
      and r['lane']==lane and r['M5']=='LOCKED' and r['publication']=='BLOCKED_PRIVATE_ONLY'
      and set(r['file_sha256'])==set(FILES),'PHASE_ARCHIVE_RECEIPT_SCOPE')
    payload={}
    for name in FILES:
        if name.endswith('.json'):
            b=safe._file(p/name)
            R(sha256(b).hexdigest()==r['file_sha256'][name],'PHASE_ARCHIVE_ARTIFACT_SHA')
            payload[name]=safe._load(b)
        else:
            # HTML is never interpreted by this archive. Retain the exact
            # original cap and secure file semantics but hash in blocks.
            R(safe._hash_file(p/name)==r['file_sha256'][name],'PHASE_ARCHIVE_ARTIFACT_SHA')
    d=payload['paired-report.json'];agg=payload['safe-summary.json']
    R(d['schema']=='GDT_STAGE_PAIRED_PRIVATE_REPORT_V1_2' and d['lane']==lane and d['M5']=='LOCKED'
      and d['publication']=='BLOCKED_PRIVATE_ONLY'
      and d['stage_score_definition']==[v12.VERSION,v12.DEFINITION_SHA256]
      and d['safe_summary']==agg and agg['schema']=='GDT_STAGE_PAIRED_SAFE_SUMMARY_V1_2'
      and agg['stage_score_version']==v12.VERSION and agg['selected_model_definition_sha256']==v12.DEFINITION_SHA256
      and agg['rank_model']=='new' and agg['formal_trade_qualification'] is None
      and agg['actual_0830']=='NOT_RUN' and agg['new_provider_requests']==0,'PHASE_ARCHIVE_REPORT_SCOPE')
    report_clock=safe._clock(d['generated_at_utc'])
    coverage=[];scopes={}
    for c in d['coverage']:
        k=(c['instrument_id'],c['period'])
        R(k not in scopes and c['period'] in base.PERIODS and c['pool'] in ('global','etf')
          and set(c['strategy_status'])==set(base.METHODS)
          and all(v in STATUSES for v in c['strategy_status'].values()),'PHASE_ARCHIVE_COVERAGE')
        cap=c.get('actual_capture_at')
        if cap is not None:R(not synthetic and safe._clock(cap)<=report_clock,'PHASE_ARCHIVE_CAPTURE_CLOCK')
        if not synthetic and 'COMPUTED' in c['strategy_status'].values():
            R(cap is not None and c.get('last_market_label') is not None and c.get('source')
              and type(c.get('source_frame_sha256'))is str and safe.HEX.fullmatch(c['source_frame_sha256']),'PHASE_ARCHIVE_SOURCE_BINDING')
        v={k:c.get(k) for k in ('instrument_id','period','pool','source','actual_capture_at','last_market_label','source_frame_sha256','strategy_status')}
        scopes[k]=v;coverage.append(v)
    events=[];byevent={}
    for row in d['pair_rows']:
        k=(row['asset'],row['period']);eid=(row['asset'],row['candidate_id'])
        R(k in scopes and eid not in byevent and row['strategy'] in base.METHODS
          and row['direction'] in ('long','short') and all(type(row[x])is str and row[x] for x in
          ('candidate_id','physical_id','structure_id','snapshot_id','phase')),'PHASE_ARCHIVE_EVENT_SCOPE')
        c=scopes[k];detail=row['detail']
        R(c['strategy_status'][row['strategy']]=='COMPUTED' and c['pool']==row['pool']
          and all(c.get(x)==row.get(x) for x in ('actual_capture_at','last_market_label','source'))
          and detail.get('formal_trade_eligible') is None and detail.get('actual_order') is False
          and all(detail[x]==row[x] for x in ('candidate_id','physical_id','structure_id','snapshot_id','strategy','direction','phase')),
          'PHASE_ARCHIVE_EVENT_BINDING')
        scores={m:_score(row,m) for m in MODELS}
        n=row['new']
        if n is not None:
            R(n['version']==v12.VERSION and n['definition_sha256']==v12.DEFINITION_SHA256
              and n['formal_trade_eligible'] is None and n['actual_order'] is False
              and all(n[x]==row[x] for x in ('candidate_id','physical_id','structure_id','snapshot_id','strategy','direction','phase'))
              and all(scores[m] is not None for m in MODELS),'PHASE_ARCHIVE_NEW_SCORE_BINDING')
        else:R(scores['v1_0'] is None and scores['v1_1'] is None,'PHASE_ARCHIVE_PARTIAL_SCORE')
        ev={x:row[x] for x in ('asset','pool','period','candidate_id','physical_id','structure_id','snapshot_id','strategy','direction','phase','actual_capture_at','last_market_label','source')}
        ev.update(scores=scores,ownership_status=None if n is None else n.get('ownership_status'),
                  cross_capture_identity='UNKNOWN_NOT_LINKED')
        events.append(ev);byevent[eid]=ev
    R(len(events)==agg['total_candidate_count'] and sum(e['scores']['new'] is not None for e in events)==agg['total_paired_count'],'PHASE_ARCHIVE_EVENT_COUNT')
    # Verify one asset once per pool, rank reliable lower and do not
    # reconstruct price or claim a board position for unranked candidates.
    R(set(d['boards'])==set(MODELS),'PHASE_ARCHIVE_BOARD_MODELS')
    boards={}
    for m in MODELS:
        R(set(d['boards'][m])=={'global','etf'},'PHASE_ARCHIVE_BOARD_POOLS')
        boards[m]={}
        for pool in ('global','etf'):
            byasset={}
            for e in events:
                score=e['scores'][m]
                if e['pool']==pool and score is not None and score['eligible']:
                    byasset.setdefault(e['asset'],[]).append(e)
            best=[sorted(rs,key=lambda e:(-e['scores'][m]['score_lower'],e['candidate_id']))[0] for rs in byasset.values()]
            expected=sorted(best,key=lambda e:(-e['scores'][m]['score_lower'],e['asset'],e['candidate_id']))[:10]
            actual=d['boards'][m][pool]
            R(len(actual)==len(expected) and len(actual)==agg['displayed_assets_by_model'][m][pool],
              'PHASE_ARCHIVE_BOARD_COUNT')
            stored=[]
            for ar,er in zip(actual,expected):
                R(all(ar[x]==er[x] for x in ('asset','candidate_id','strategy','direction'))
                  and ar['score_lower']==er['scores'][m]['score_lower'],'PHASE_ARCHIVE_BOARD_ORDER')
                stored.append({x:ar[x] for x in ('asset','candidate_id','strategy','direction','score_lower','direction_conflict')})
            boards[m][pool]=stored
    # Capture+scope+version identity intentionally excludes generated clock.
    # Re-render of identical source under same model cannot create history twice.
    coverage.sort(key=lambda c:(c['instrument_id'],c['period']))
    rid=safe._hash([lane,d['stage_score_definition'],coverage])
    meta={'report_id':rid,'lane':lane,'model_definition':d['stage_score_definition'],'receipt_sha256':expected_receipt_sha256,
          'file_sha256':r['file_sha256'],'report_clock_utc':report_clock,'coverage':coverage,'boards':boards,
          'event_count':len(events),'publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED'}
    return meta,events


def _db(index_root,synthetic,write):
    p=safe._dir(index_root);f=p/DB
    if not f.exists():
        if not write:return None
        os.close(os.open(f,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600))
    s=f.lstat()
    R(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o600 and s.st_nlink==1,'PHASE_ARCHIVE_DB_MODE')
    c=sqlite3.connect(f if write else f.as_uri()+'?mode=ro',uri=not write,timeout=5)
    try:
        c.execute('PRAGMA trusted_schema=OFF');c.execute('PRAGMA foreign_keys=ON')
        if write:
            c.execute('PRAGMA journal_mode=DELETE');c.execute('PRAGMA synchronous=FULL')
            c.executescript('''
            CREATE TABLE IF NOT EXISTS identity(k TEXT PRIMARY KEY,v TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reports(report_id TEXT PRIMARY KEY,metadata_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events(report_id TEXT NOT NULL REFERENCES reports(report_id),asset TEXT NOT NULL,candidate_id TEXT NOT NULL,event_json TEXT NOT NULL,PRIMARY KEY(report_id,asset,candidate_id));
            ''')
        identity={'schema':'GDT_PHASE_PRIVATE_ARCHIVE_V1','lane':safe.SYNTH if synthetic else safe.PRIVATE}
        old=dict(c.execute('SELECT k,v FROM identity'))
        if not old and write:
            with c:c.executemany('INSERT INTO identity VALUES(?,?)',identity.items())
        else:R(old==identity,'PHASE_ARCHIVE_DB_LANE')
        R(c.execute('PRAGMA quick_check').fetchone()==('ok',),'PHASE_ARCHIVE_DB_INTEGRITY')
        return c
    except BaseException:c.close();raise


def index(report_dir,index_root,*,expected_receipt_sha256,synthetic=False):
    """Private reviewed receipt-backed append. Existing report is not modified."""
    report,idx=safe._paths(report_dir,index_root)
    meta,events=_verify(report,expected_receipt_sha256,synthetic)
    rid=meta['report_id']
    with closing(_db(idx,synthetic,True)) as db:
        with db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT metadata_json FROM reports WHERE report_id=?',(rid,)).fetchone()
            if old:
                current=db.execute('SELECT event_json FROM events WHERE report_id=? ORDER BY asset,candidate_id',(rid,)).fetchall()
                R(safe._load(old[0])==meta and [safe._load(x[0]) for x in current]==sorted(events,key=lambda x:(x['asset'],x['candidate_id'])),
                  'PHASE_ARCHIVE_REPORT_ID_CONFLICT')
                status='EXACT_DUPLICATE_NOOP'
            else:
                db.execute('INSERT INTO reports VALUES(?,?)',(rid,safe._dump(meta)))
                db.executemany('INSERT INTO events VALUES(?,?,?,?)',[(rid,e['asset'],e['candidate_id'],safe._dump(e)) for e in events])
                status='APPEND_PRIVATE_PHASE_ARCHIVE_INDEXED'
            # Verify exact pinned artifacts again after acquiring the writer
            # and staging the rows, so an interrupted/mutated file rolls back.
            R(_verify(report,expected_receipt_sha256,synthetic)==(meta,events),
              'PHASE_ARCHIVE_ARTIFACT_CHANGED_BEFORE_COMMIT')
        R(db.execute('PRAGMA quick_check').fetchone()==('ok',),'PHASE_ARCHIVE_DB_INTEGRITY')
    return {'schema':'GDT_PHASE_PRIVATE_ARCHIVE_RESULT_V1','status':status,'lane':meta['lane'],'event_count':len(events),
            'new_board_asset_counts':{p:len(v) for p,v in meta['boards']['new'].items()},
            'model_version':meta['model_definition'][0],'report_id':rid,
            'cross_capture_identity':'UNKNOWN_NOT_LINKED','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}


def status(index_root,*,synthetic=False):
    idx=safe._dir(index_root);R(idx.name=='data','PHASE_ARCHIVE_INDEX_DATA_DIRECTORY')
    db=_db(idx,synthetic,False)
    if db is None:return {'status':'NO_PHASE_ARCHIVE_INDEX','report_count':None,'event_count':None}
    with closing(db):
        db.execute('PRAGMA query_only=ON')
        count=db.execute('SELECT count(*) FROM reports').fetchone()[0]
        events=db.execute('SELECT count(*) FROM events').fetchone()[0]
        reports=[safe._load(v[0]) for v in db.execute('SELECT metadata_json FROM reports')]
    return {'status':'PRIVATE_PHASE_ARCHIVE_INDEX_READ','report_count':count,'event_count':events,
            'latest_report_clock_utc':max((r['report_clock_utc'] for r in reports),default=None),
            'current_report_freshness':'NOT_ESTABLISHED','publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED'}
