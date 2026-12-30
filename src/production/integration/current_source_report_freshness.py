"""Source-only current formal freshness, independent of PA/G, A and Attention.

The normal owner registration is required. This route does not use B's
provider-tail diagnostics, create a formal data grant, or collect data.
"""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import sqlite3,re
import pandas as pd
from . import formal_v2_transport as tr
from src.production.structure.formal_current_freshness import (
    CurrentFreshnessEvidence,parse_registered,verify_actual_current_freshness,PERIODS)
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest

@dataclass(frozen=True)
class _SourceReceipt:
    iid:str
    db_path:str
    physical_source_snapshot:str
    decision_at:str
    market_at:str
    review_sha256:str
    calendar_sha256:str|None
    source_authority_verified:bool
    market_latest_verified:bool
    legal_latest_available_verified:bool
    status:str
    periods:tuple

def _clock(x):
    t=pd.Timestamp(x)
    if t.tz is None or pd.isna(t):raise ValueError('FORMAL_SOURCE_CLOCK_INVALID')
    return t.tz_convert('UTC')
def _need(ok,reason):
    if not ok:raise ValueError(reason)
def _status(v):
    return v if isinstance(v,str) and re.fullmatch('[A-Z0-9_:,]{1,160}',v) else 'FORMAL_SOURCE_EVIDENCE_UNVERIFIED'

def _receipt(request,evidence,native_calendar,verdict):
    """Internal receipt only, after a genuine fixed verifier invocation."""
    x=parse_registered(evidence);decision=_clock(request.decision_at);market=_clock(request.market_as_of)
    calendar=None if native_calendar is None else native_calendar.independently_registered_sha256
    _need((x['instrument_id'],x['source_snapshot_id'])==(request.instrument_id,request.snapshot_id)
          and _clock(x['analysis_at'])==decision and _clock(x['market_as_of'])==market
          and x['historical_calendar_sha256']==calendar and verdict.get('M5')=='LOCKED','FORMAL_SOURCE_RECEIPT_SCOPE')
    authority=verdict.get('source_authority_verified') is True
    if authority:
        _need(_clock(verdict['analysis_at'])==decision and _clock(verdict['market_as_of'])==market
              and verdict.get('review_sha256')==evidence.independently_registered_sha256
              and set(verdict['periods'])==set(PERIODS),'FORMAL_SOURCE_RECEIPT_ACTUAL_SCOPE')
    latest=authority and verdict.get('actual_latest_market_verified')is True
    legal=authority and verdict.get('latest_legal_available_verified')is True
    periods=tuple((tf,_status(row.get('status')),row.get('missing_due_or_published_count'),
                   row.get('reviewed_pending_publication_count')) for tf,row in sorted(verdict.get('periods',{}).items())) if authority else ()
    return _SourceReceipt(request.instrument_id,str(request.db_path),request.snapshot_id,decision.isoformat(),
        market.isoformat(),evidence.independently_registered_sha256,calendar,authority,latest,legal,
        _status(verdict.get('status')),periods)

def _same_receipt(r,db,x,pin,now):
    # Only a same-process verified object is reused; report JSON is never an
    # input. Compare the independently registered bytes pin and private DB.
    return (type(r)is _SourceReceipt and r.iid==x['instrument_id'] and r.db_path==str(db)
            and r.physical_source_snapshot==x['source_snapshot_id'] and _clock(r.decision_at)==now
            and _clock(r.market_at)==_clock(x['market_as_of']) and r.review_sha256==pin['sha256']
            and r.calendar_sha256==x['historical_calendar_sha256']
            and (r.calendar_sha256==pin.get('calendar_sha256') if 'calendar_sha256'in pin else True))

def _read_pin(root,pin):
    raw=tr._read(root,pin['file'],tr.MAX_REVIEW)
    _need(sha256(raw).hexdigest()==pin['sha256'],'FORMAL_SOURCE_FRESHNESS_PIN_MISMATCH')
    e=CurrentFreshnessEvidence(raw,pin['sha256']);x=parse_registered(e)
    return e,x

def _calendar(root,pin,x):
    expected=x['historical_calendar_sha256']
    if expected is None:
        _need('calendar_file' not in pin,'FORMAL_SOURCE_UNEXPECTED_NATIVE_CALENDAR')
        return None
    _need(pin.get('calendar_sha256')==expected and pin.get('calendar_file'),
          'FORMAL_SOURCE_NATIVE_CALENDAR_NOT_REGISTERED')
    raw=tr._read(root,pin['calendar_file'],tr.MAX_REVIEW)
    _need(sha256(raw).hexdigest()==expected,'FORMAL_SOURCE_NATIVE_CALENDAR_PIN_MISMATCH')
    from src.production.structure.formal_native_fx_calendar import NativeFXCalendarEvidence
    return NativeFXCalendarEvidence(raw,expected)

def _row(iid,r=None,status='FORMAL_SOURCE_CURRENT_REVIEW_NOT_REGISTERED'):
    if r is None:return {'instrument_id':iid,'status':status,'source_authority_verified':False,
                         'actual_latest_market_verified':False,'latest_legal_available_verified':False,'periods':{}}
    return {'instrument_id':iid,'status':r.status,'source_authority_verified':r.source_authority_verified,
            'actual_latest_market_verified':r.market_latest_verified,'latest_legal_available_verified':r.legal_latest_available_verified,
            'decision_at':r.decision_at,'market_as_of':r.market_at,
            'periods':{tf:{'status':s,'missing_due_or_published_count':n,'reviewed_pending_publication_count':p}
                       for tf,s,n,p in r.periods}}

def _summary(wanted,rows,now):
    current=[r for r in rows if r['source_authority_verified'] is True and r['actual_latest_market_verified'] is True and
             set(r['periods'])==set(PERIODS) and _clock(r['decision_at'])==now]
    complete=bool(wanted) and len(set(wanted))==len(wanted)==len(rows)==len(current) and {r['instrument_id'] for r in current}==set(wanted)
    return {'schema':'GDT_PRIVATE_FORMAL_SOURCE_FRESHNESS_COVERAGE_V1','status':'FORMAL_SOURCE_CURRENT_COMPLETE' if complete else
            'FORMAL_SOURCE_CURRENT_PARTIAL' if current else 'FORMAL_SOURCE_CURRENT_UNVERIFIED','decision_at':now.isoformat(),
            'requested_asset_count':len(wanted),'verified_latest_asset_count':len(current),
            'verified_legal_available_asset_count':sum(r.get('latest_legal_available_verified')is True for r in rows),
            'actual_latest_market_verified':complete,'formal_A_board_complete':False,'formal_trade_eligible':None,
            'B_provider_tail_current_verified_by_this_proof':False,'per_asset':rows,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}

def verify_registered_current_source_coverage(directory,*,assets,analysis_at,source_receipts=()):
    """Fixed private production source verification, no quote/strategy needed."""
    wanted=tuple(assets);now=_clock(analysis_at);out=[]
    if directory is None:return _summary(wanted,[_row(i)for i in wanted],now)
    try:
        from .current_inventory_producer import _current_trust
        from src.research_simplified.hybrid_personal_formal_a_board import _scope_allowed,roster_rows
        _need(len(set(wanted))==len(wanted) and _scope_allowed(set(wanted),{a['instrument_id']:a for a in roster_rows()}),
              'FORMAL_SOURCE_AUTHORIZED_SCOPE_INVALID')
        root=tr.private_dir(Path(directory));pins=_current_trust(root,set(wanted))
    except (ValueError,TypeError,KeyError,AttributeError,OSError,sqlite3.Error) as e:
        return _summary(wanted,[_row(i,status=_status(str(e)))for i in wanted],now)
    if not pins:return _summary(wanted,[_row(i)for i in wanted],now)
    for iid in wanted:
        if iid not in pins:out.append(_row(iid));continue
        try:
            pin=pins[iid];e,x=_read_pin(root,pin)
            _need(x['instrument_id']==iid and _clock(x['analysis_at'])==now and _clock(x['market_as_of'])<=now,
                  'FORMAL_SOURCE_CURRENT_REVIEW_SCOPE_OR_CLOCK_MISMATCH')
            db=tr.private_file(root,'source.sqlite')
            _need(not any(Path(str(db)+s).exists() or Path(str(db)+s).is_symlink() for s in ('-wal','-shm','-journal')),
                  'FORMAL_SOURCE_IMMUTABLE_DB_SIDECAR')
            existing=[r for r in source_receipts if _same_receipt(r,db,x,pin,now)]
            _need(len(existing)<=1,'FORMAL_SOURCE_DUPLICATE_IN_PROCESS_RECEIPT')
            if existing:
                out.append(_row(iid,existing[0]));continue
            cal=_calendar(root,pin,x)
            from src.production.data.pipeline import load_config
            matches=[a for a in load_config()[0]['instruments'] if a['instrument_id']==iid]
            _need(len(matches)==1 and bool(matches[0].get('required_execution')),'FORMAL_SOURCE_CANONICAL_ASSET_SCOPE')
            # Source verifier independently checks all four native periods;
            # execution TF is merely the valid existing source query scope.
            tf=sorted(matches[0]['required_execution'])[0]
            q=ActualAttentionRequest(db,x['source_snapshot_id'],iid,tf,x['market_as_of'],now)
            verdict=verify_actual_current_freshness(q,e,native_calendar=cal)
            out.append(_row(iid,_receipt(q,e,cal,verdict)))
        except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,OSError,sqlite3.Error) as e:
            out.append(_row(iid,status=_status(str(e))))
    return _summary(wanted,out,now)
