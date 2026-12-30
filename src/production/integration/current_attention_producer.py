"""Private current Attention-only input loader. No strategy/quote/cost packet.

The existing private directory, owner-pinned current freshness registration,
immutable source and registry DBs are reused. New narrow attention packet
pin is separately registered by the owner; this reader never issues pins.
Legacy V1 full score can run through already-verified in-process clock,
but no portable V1 verified snapshot transport is currently admitted.
"""
from contextlib import contextmanager,closing
from hashlib import sha256
from pathlib import Path
import re,sqlite3
import pandas as pd
from . import formal_v2_transport as tr
from .formal_v2_clock import V2SnapshotClockEvidence
from .independent_attention_v2 import CurrentAttentionInput,compute_actual_attention_boards
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest
from src.production.structure.registry import ZoneRegistry
from src.collectors import hybrid_personal_catalog as catalog

TRUST='attention-trust.json'
FRESH_TRUST='current-inventory-trust.json'
TRUST_SCHEMA='GDT_PRIVATE_CURRENT_ATTENTION_TRUST_V1'
PACKET_SCHEMA='GDT_PRIVATE_CURRENT_ATTENTION_REQUEST_V1'
ASSET=re.compile(r'[AGR][0-9]{2}\Z')
REVIEW=re.compile(r'review-[A-Za-z0-9_-]{1,72}\.json\Z')
CALENDAR=re.compile(r'calendar-[A-Za-z0-9_-]{1,72}\.json\Z')
SHA=tr.SHA
REASON=re.compile(r'[A-Z0-9_:,]{1,160}\Z')

def _need(ok,reason):
    if not ok:raise ValueError(reason)
def _clock(x):
    t=pd.Timestamp(x);_need(t.tz is not None and not pd.isna(t),'ATTENTION_CURRENT_CLOCK_INVALID')
    return t.tz_convert('UTC')
def _reason(ex):
    msg=str(ex);return msg if REASON.fullmatch(msg) else 'ATTENTION_PRIVATE_INPUT_REJECTED:'+type(ex).__name__.upper()
def _scope(assets):
    universe={a['instrument_id']:a for a in catalog.rows()}
    wanted=set(assets)
    return (bool(wanted) and len(wanted)==len(assets) and wanted<=universe.keys()
            and not any(a=='G30' or universe[a]['symbol'].replace('/','').upper() in catalog.PRIMARY+catalog.SIX_EXPANSION
                        for a in wanted))
def _registered(root,name,pin,limit):
    _need(type(pin)is str and SHA.fullmatch(pin),'ATTENTION_REGISTERED_PIN_REQUIRED')
    raw=tr._read(root,name,limit)
    _need(sha256(raw).hexdigest()==pin,'ATTENTION_REGISTERED_BYTES_MISMATCH')
    return raw
def _trust(root):
    x=tr._json(tr._read(root,TRUST,tr.MAX_REVIEW),tr.MAX_REVIEW)
    _need(set(x)=={'schema','assets'} and x['schema']==TRUST_SCHEMA and type(x['assets'])is dict,'ATTENTION_OWNER_TRUST_SHAPE')
    for iid,p in x['assets'].items():
        _need(ASSET.fullmatch(iid) and type(p)is dict and set(p)=={'packet_sha256','review_sha256','calendar_sha256'}
              and type(p['packet_sha256'])is str and SHA.fullmatch(p['packet_sha256'])
              and type(p['review_sha256'])is str and SHA.fullmatch(p['review_sha256'])
              and (p['calendar_sha256'] is None or type(p['calendar_sha256'])is str and SHA.fullmatch(p['calendar_sha256'])),
              'ATTENTION_OWNER_TRUST_ASSET_PIN_INVALID')
    return x['assets']
def _packet(root,iid,pin,now):
    # Parse/authenticate packet entirely before touching private databases.
    raw=_registered(root,f'attention-{iid}.json',pin['packet_sha256'],tr.MAX_PACKET)
    x=tr._json(raw)
    if x.get('schema')=='GDT_PRIVATE_CURRENT_ATTENTION_LEGACY_REQUEST_V1':
        raise ValueError('ATTENTION_LEGACY_PORTABLE_VERIFIED_CLOCK_NOT_IMPLEMENTED')
    tr.shape(x,{'schema','lane','universe','source_snapshot_id','market_as_of','analysis_at','registry_scope','review_file','calendar_file'})
    _need(x['schema']==PACKET_SCHEMA and x['lane']=='ACTUAL_REVIEW_ONLY','ATTENTION_CURRENT_PACKET_LANE')
    market,decision=_clock(x['market_as_of']),_clock(x['analysis_at'])
    _need(market<=decision==now<=pd.Timestamp.now(tz='UTC'),'ATTENTION_CURRENT_PACKET_CLOCK')
    from src.production.structure.formal_obstacle_v2_materialization import parse_completion_reference
    ref=parse_completion_reference(x['universe'])
    u=tr.universe(x['universe']) if ref is None else ref
    r=u.root if ref is None else ref
    _need((ref is not None or r.lane=='ACTUAL_REVIEW_ONLY') and r.instrument_id==iid and _clock(r.market_as_of)==market
          and isinstance(x['source_snapshot_id'],str) and bool(x['source_snapshot_id'].strip())
          and isinstance(x['registry_scope'],str) and bool(x['registry_scope'].strip()),'ATTENTION_CURRENT_UNIVERSE_SCOPE')
    _need(ref is None or (ref.source_snapshot_id==x['source_snapshot_id'] and ref.registry_scope==x['registry_scope']
                           and _clock(ref.registry_known_at)<=decision),'ATTENTION_COMPLETION_REFERENCE_SCOPE')
    name=x['review_file'];_need(type(name)is str and REVIEW.fullmatch(name),'ATTENTION_CURRENT_REVIEW_NAME')
    review=_registered(root,name,pin['review_sha256'],tr.MAX_REVIEW)
    cname=x['calendar_file'];cal=None
    if cname is not None:
        _need(type(cname)is str and CALENDAR.fullmatch(cname),'ATTENTION_CURRENT_CALENDAR_NAME')
        from src.production.structure.formal_native_fx_calendar import NativeFXCalendarEvidence
        cal=NativeFXCalendarEvidence(_registered(root,cname,pin['calendar_sha256'],tr.MAX_REVIEW),pin['calendar_sha256'])
    else:_need(pin['calendar_sha256'] is None,'ATTENTION_REGISTERED_CALENDAR_OMITTED')
    return x,u,review,cal

@contextmanager
def load_current_attention_inputs(directory,*,assets,analysis_at,raw_state_db=None):
    """Yield admitted typed inputs + per-asset blockers; registry read-only."""
    wanted=tuple(assets);bad={};inputs=[]
    try:
        now=_clock(analysis_at);_need(_scope(wanted),'ATTENTION_AUTHORIZED_SCOPE_INVALID_OR_FROZEN')
        root=tr.private_dir(Path(directory));pins=_trust(root)
        # Reuse the existing owner-registered current freshness trust contract
        # and its parser; no per-path trade request or trust.json needed.
        from .current_inventory_producer import _current_trust
        freshpins=_current_trust(root,set(wanted))
        db=tr.private_file(root,'source.sqlite');regpath=tr.private_file(root,'registry.sqlite')
        for p in (db,regpath):
            _need(not any(Path(str(p)+s).exists() or Path(str(p)+s).is_symlink() for s in ('-wal','-shm','-journal')),
                  'ATTENTION_IMMUTABLE_SOURCE_SIDECAR')
        # Validate all owner-pinned scope files before opening the registry.
        records=[]
        for iid in wanted:
            try:
                _need(iid in pins and iid in freshpins,'ATTENTION_CURRENT_REVIEW_NOT_REGISTERED')
                x,u,review,cal=_packet(root,iid,pins[iid],now)
                fp=freshpins[iid];fraw=_registered(root,fp['file'],fp['sha256'],tr.MAX_REVIEW)
                from src.production.structure.formal_current_freshness import CurrentFreshnessEvidence
                fresh=CurrentFreshnessEvidence(fraw,fp['sha256'])
                records.append((iid,x,u,review,cal,fresh))
            except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,OSError,ImportError) as ex:bad[iid]=_reason(ex)
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,OSError,ImportError,sqlite3.Error) as ex:
        yield (),{i:_reason(ex) for i in wanted};return
    if not records:
        yield (),bad;return
    # As in original transport, bypass initializing constructor and open
    # existing registry in read-only/query_only mode. Never issue a new batch.
    reg=ZoneRegistry.__new__(ZoneRegistry);reg.path=regpath
    try:
        conn=sqlite3.connect(regpath.as_uri()+'?mode=ro',uri=True)
    except sqlite3.Error:
        yield (),{i:'ATTENTION_ACTUAL_REGISTRY_READONLY_UNAVAILABLE' for i in wanted};return
    with closing(conn):
        conn.row_factory=sqlite3.Row;conn.execute('PRAGMA query_only=ON');reg.db=conn
        for iid,x,u,review,cal,fresh in records:
            try:
                from src.production.structure.formal_obstacle_v2_materialization import V2CompletionReference,resolve_actual_completion
                if type(u)is V2CompletionReference:
                    clock=resolve_actual_completion(root,u,db_path=db,registry=reg,native_calendar=cal,
                        latest_decision_at=now,expected_asset=iid,expected_source_snapshot=x['source_snapshot_id'],
                        expected_registry_scope=x['registry_scope'],expected_market_as_of=x['market_as_of'],
                        expected_review_bytes=review,expected_review_sha256=pins[iid]['review_sha256'],raw_state_db=raw_state_db)
                    universe=clock.universe
                else:
                    universe=u
                    clock=V2SnapshotClockEvidence(u,db,reg,x['registry_scope'],now,review,pins[iid]['review_sha256'],x['source_snapshot_id'],cal)
                source=ActualAttentionRequest(db,x['source_snapshot_id'],iid,universe.root.execution_timeframe,_clock(x['market_as_of']),now)
                inputs.append(CurrentAttentionInput(source,fresh,clock,native_calendar=cal))
            except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,OSError,ImportError,sqlite3.Error) as ex:bad[iid]=_reason(ex)
        yield tuple(inputs),bad

def produce_private_current_attention(directory,*,assets,analysis_at,state_db=None,source_receipts=None):
    """Independent private daily route. No actual A or B strategy dependency.

    Prospective raw role observations may be retained in the ordinary
    already-backed-up private SQLite, using only a presently independently
    verified actual source/role clock. No historical backfill or new authority.
    """
    with load_current_attention_inputs(directory,assets=assets,analysis_at=analysis_at,raw_state_db=state_db) as (inputs,bad):
        result=compute_actual_attention_boards(inputs,source_receipts=source_receipts) if source_receipts is not None else compute_actual_attention_boards(inputs);observations=[]
        if state_db is not None:
            # Prospective raw versions must not be circularly contingent on
            # already having a fully verified historical raw role. The exact
            # independently reconciled current source is required, and the
            # raw observer independently recomputes the role evidence itself.
            proved={r['instrument_id'] for r in result.get('per_asset',()) if r.get('actual_current_source_reconciled') is True}
            for inp in inputs:
                if (type(inp.clock)is not V2SnapshotClockEvidence or inp.source.instrument_id not in proved):continue
                try:
                    from src.production.structure.formal_raw_role_state import observe_actual_raw_roles
                    clock=inp.clock
                    row=observe_actual_raw_roles(state_db,inp.source,registry=clock.registry,registry_scope=clock.registry_scope,
                        logical_snapshot_id=clock.universe.root.snapshot_id,registry_known_at=clock.universe.root.registry_known_at,
                        native_calendar=inp.native_calendar)
                    observations.append({'instrument_id':inp.source.instrument_id,**{k:row[k] for k in ('status','reason','versioned_roles','unknown_roles','formal_role_ready') if k in row}})
                except (ValueError,TypeError,AttributeError,KeyError,OSError,sqlite3.Error,ImportError):
                    observations.append({'instrument_id':inp.source.instrument_id,'status':'UNKNOWN','formal_role_ready':False})
        return {**result,'input_blockers':bad,'requested_input_asset_count':len(tuple(assets)),
                'raw_role_observations':observations,'publication':'BLOCKED_PRIVATE_ONLY',
                'actual_A_board_complete':False,'formal_trade_eligible':None}
