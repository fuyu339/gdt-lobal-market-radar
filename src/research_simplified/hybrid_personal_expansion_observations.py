"""Private operational receipts for real optional collection, not market science.

Stored in the existing quota SQLite and committed with the same ordinary
production backup. No new network, data source, public output or report rewrite.
"""
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path
import json,re,sqlite3
from . import hybrid_simple_backup as b

def _code(v):return v if isinstance(v,str) and re.fullmatch(r'[A-Z0-9_]{1,100}',v) else 'UNKNOWN'
def _asset(v):return isinstance(v,str) and re.fullmatch(r'[GAR][0-9]{2}',v) is not None
def _nonnegative(v):return v if type(v)is int and v>=0 else None

def record(data,stage,outcome):
    pages=[]
    for row in outcome.get('pages',()):
        if not isinstance(row,dict) or not _asset(row.get('asset')) or row.get('period') not in ('D1','H4'):continue
        pages.append({'asset':row['asset'],'period':row['period'],
                      'status':_code(row.get('status','CAPTURED' if type(row.get('valid_rows'))is int else 'UNKNOWN')),
                      'valid_page_rows':_nonnegative(row.get('valid_rows')),
                      'invalid_page_rows':_nonnegative(row.get('invalid_rows'))})
    metadata=[{'asset':r['asset'],'status':_code(r.get('status'))} for r in outcome.get('expansion_metadata',{}).get('status_by_asset',()) if isinstance(r,dict) and _asset(r.get('asset'))]
    usage=outcome.get('usage',{});usage=usage if isinstance(usage,dict) else {}
    row={'schema':'GDT_PRIVATE_EXPANSION_STAGE_V1','recorded_at_utc':datetime.now(timezone.utc).isoformat(),
         'batch':stage['batch'],'stage':stage['stage'],'status':_code(stage['status']),
         'actual_request_entries':_nonnegative(outcome.get('actual_requests')),
         'confirmed_http_200':_nonnegative(outcome.get('confirmed_http_200')),
         'deferred_pages':_nonnegative(outcome.get('deferred_pages')),
         'observed_provider_usage':{k:_nonnegative(usage.get(k)) for k in ('current_usage','plan_limit','daily_usage','plan_daily_limit')},
         'page_observations':pages,'metadata_observations':metadata,
         'valid_page_rows_sum':sum(r['valid_page_rows'] or 0 for r in pages),
         'counts_are_pages_not_scientific_or_deduplicated_market_coverage':True,
         'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
    raw=b.canonical(row);pin=b.sha(raw)
    path=Path(data)/'personal-quota.sqlite';b.source(path)
    with closing(sqlite3.connect(path,timeout=5)) as q:
        with q:
            q.execute('CREATE TABLE IF NOT EXISTS expansion_stage_receipts(receipt_id TEXT PRIMARY KEY,recorded_at_utc TEXT NOT NULL,receipt_json TEXT NOT NULL)')
            q.execute('INSERT INTO expansion_stage_receipts VALUES(?,?,?)',(pin,row['recorded_at_utc'],raw.decode()))
    return pin

def read(q,*,limit=50):
    if type(limit)is not int or not 1<=limit<=200:raise ValueError('EXPANSION_RECEIPT_LIMIT')
    if not q.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='expansion_stage_receipts'").fetchone():return []
    out=[]
    for pin,stamp,raw in q.execute('SELECT receipt_id,recorded_at_utc,receipt_json FROM expansion_stage_receipts ORDER BY recorded_at_utc DESC,receipt_id DESC LIMIT ?',(limit,)):
        if b.sha(raw.encode())!=pin:raise ValueError('EXPANSION_RECEIPT_HASH')
        r=json.loads(raw)
        if r.get('schema')!='GDT_PRIVATE_EXPANSION_STAGE_V1' or r.get('recorded_at_utc')!=stamp or r.get('M5')!='LOCKED' or r.get('publication')!='BLOCKED_PRIVATE_ONLY':raise ValueError('EXPANSION_RECEIPT_SCOPE')
        out.append(r)
    return out
