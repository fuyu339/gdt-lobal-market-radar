"""Operator-registered optional complete inception-root typed V2 scope.

No discovery of a fictional market inception from cache age, no unconditional
historical replay, no quote packet required to establish current raw source.
A separately registered actual official-root review is required for this path.
"""
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import json,re,sqlite3
import pandas as pd
from . import formal_v2_transport as tr
from .formal_v2_clock import V2SnapshotClockEvidence
from .pa_adapter import historical_prefix_digests
from src.production.structure.formal_genesis_seed_v2 import (OfficialMarketInceptionEvidence,verify_actual_official_genesis,_parse,NATIVE_SCHEMA)
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest,_approved_current_source
from src.production.structure.formal_current_freshness import CurrentFreshnessEvidence,verify_actual_current_freshness,parse_registered
from src.production.structure.formal_replay import _availability_digests
from src.production.structure.registry import ZoneRegistry
from src.production.structure.formal_obstacle_v2_materialization import parse_completion_reference,resolve_actual_completion

CATALOG_SCHEMA='GDT_V2_OFFICIAL_GENESIS_CATALOG_INDEX_V1'
NATIVE_CATALOG_SCHEMA='GDT_V2_OFFICIAL_NATIVE_FX_GENESIS_CATALOG_INDEX_V1'
def _need(ok,reason):
    if not ok:raise ValueError(reason)
def _clock(v):
    x=pd.Timestamp(v);_need(x.tz is not None and not pd.isna(x),'GENESIS_LOADER_CLOCK_INVALID')
    return x.tz_convert('UTC')
def _registered(root,name,pin,limit):
    _need(type(pin)is str and tr.SHA.fullmatch(pin),'GENESIS_LOADER_PIN_REQUIRED')
    raw=tr._read(root,name,limit)
    _need(sha256(raw).hexdigest()==pin,'GENESIS_LOADER_REGISTERED_BYTES_MISMATCH')
    return raw

def validate_genesis_registration(asset_id,registration):
    base={'file','sha256','logical_snapshot_id','registry_scope'}
    _need(type(registration)is dict and set(registration) in (base,base|{'catalog_file','catalog_sha256'})
          and all(type(x)is str and x.strip() for x in registration.values())
          and registration['file']==f'review-genesis-{asset_id}.json' and tr.SHA.fullmatch(registration['sha256']),
          'GENESIS_LOADER_REGISTRATION_INVALID')
    if 'catalog_file' in registration:
        _need(registration['catalog_file']==f'review-genesis-catalog-{asset_id}.json'
              and tr.SHA.fullmatch(registration['catalog_sha256']),'GENESIS_LOADER_CATALOG_REGISTRATION_INVALID')

@dataclass(frozen=True)
class GenesisSourceGroup:
    asset:dict
    snapshot_id:str
    rules_hash:str
    decision_at:object
    market_as_of:object
    frames:dict
    source_snapshot_id:str
    source_db_path:Path
    native_calendar:object=None

def _required(frames,asset,genesis,now):
    """Exact frozen prewarmup prior onward, never recent-window substitution."""
    _need(genesis.get('status')=='ACTUAL_OFFICIAL_GENESIS_PRE_WARMUP_BOUND_VERIFIED'
          and genesis.get('source_authority_verified') is True and genesis.get('initial_pre_warmup_seed_verified') is True
          and set(genesis['first_possible_signals'])==set(asset['required_execution']),'GENESIS_LOADER_OFFICIAL_BOUND_REQUIRED')
    out={}
    for tf,b in genesis['first_possible_signals'].items():
        f=frames[tf];j=b['first_qualified_prior_index'];i=b['first_possible_signal_index']
        _need(type(j)is int and type(i)is int and 0<=j<i==j+1<len(f) and
              _clock(b['first_qualified_prior_close'])==_clock(f.index[j]) and
              _clock(b['first_possible_signal_close'])==_clock(f.index[i]),'GENESIS_LOADER_FIRST_REQUIRED_CLOCK_MISMATCH')
        for k in range(j,len(f)):
            market=_clock(f.index[k]);deadline=_clock(f.iloc[k+1].bar_start) if k+1<len(f) else _clock(now)
            _need(market<=deadline<=_clock(now),'GENESIS_LOADER_CONSUMING_CLOCK_INVALID')
            out[(tf,market.isoformat())]=deadline
    return out

def _identity(c):
    return (c.universe.proof_digest,c.independently_registered_review_sha256,c.source_snapshot_id,str(c.db_path),
            c.registry_scope,_clock(c.decision_at),c.native_calendar)

def _archive_clocks(group,archive,expected,scope):
    clocks={}
    for p in archive.values():
        _need(type(p)is tr.PreparedRequest and p.synthetic is False,'GENESIS_LOADER_PREPARED_REQUEST_REQUIRED')
        values=(p.historical.prior_clock,p.historical.signal_clock) if p.strategy=='PA' else (
            p.request.zone.clock,p.request.obstacles.clock,p.request.quote.confirmation_clock)
        for c in values:
            if type(c)is not V2SnapshotClockEvidence:continue
            r=c.universe.root;k=(r.execution_timeframe,_clock(r.market_as_of).isoformat())
            if k not in expected:continue
            _need((r.instrument_id,r.snapshot_id,r.rules_hash,r.lane)==
                  (group.asset['instrument_id'],group.snapshot_id,group.rules_hash,'ACTUAL_REVIEW_ONLY')
                  and c.db_path==group.source_db_path and c.registry_scope==scope and (c.native_calendar is None)==(group.native_calendar is None)
                  and _clock(c.decision_at)<=expected[k],'GENESIS_LOADER_ARCHIVE_CLOCK_SCOPE')
            if k in clocks:_need(_identity(c)==_identity(clocks[k]),'GENESIS_LOADER_ARCHIVE_CLOCK_CONFLICT')
            else:clocks[k]=c
    return clocks

def _catalog_refs(root,registration,group,expected):
    if 'catalog_file' not in registration:return {}
    raw=_registered(root,registration['catalog_file'],registration['catalog_sha256'],tr.MAX_PACKET)
    x=tr._json(raw,tr.MAX_PACKET)
    tr.shape(x,('schema','references'));native=group.native_calendar is not None
    _need(x['schema']==(NATIVE_CATALOG_SCHEMA if native else CATALOG_SCHEMA) and type(x['references'])is list,'GENESIS_LOADER_CATALOG_INDEX_SCHEMA')
    refs={}
    for xref in x['references']:
        cal=None
        if native:
            tr.shape(xref,('reference','calendar_file','calendar_sha256'))
            cal=_calendar(root,xref['calendar_file'],xref['calendar_sha256'])
            xref=xref['reference']
        ref=parse_completion_reference(xref);_need(ref is not None,'GENESIS_LOADER_CATALOG_REFERENCE_REQUIRED')
        k=(ref.execution_timeframe,_clock(ref.market_as_of).isoformat())
        _need(k in expected and k not in refs and ref.instrument_id==group.asset['instrument_id'] and
              ref.logical_snapshot_id==group.snapshot_id and ref.registry_scope==registration['registry_scope']
              and _clock(ref.registry_known_at)<=expected[k],'GENESIS_LOADER_CATALOG_REFERENCE_SCOPE')
        refs[k]=(ref,cal)
    return refs

def _collect_complete_clocks(group,archive,expected,registration,root,reg,state_db):
    clocks=_archive_clocks(group,archive,expected,registration['registry_scope'])
    refs=_catalog_refs(root,registration,group,expected)
    # Before expensive actual clock readbacks, require complete referenced
    # calendar membership. Missing data never launches a massive partial scan.
    _need(set(clocks)|set(refs)==set(expected),'GENESIS_LOADER_COMPLETE_ALL_PRIOR_CLOCKS_MISSING')
    for k,(ref,cal) in refs.items():
        clock=resolve_actual_completion(root,ref,db_path=group.source_db_path,registry=reg,native_calendar=cal,
            latest_decision_at=expected[k],expected_asset=group.asset['instrument_id'],expected_timeframe=k[0],
            expected_registry_scope=registration['registry_scope'],expected_market_as_of=k[1],raw_state_db=state_db)
        _need(clock.universe.root.rules_hash==group.rules_hash,'GENESIS_LOADER_RULESET_MISMATCH')
        if k in clocks:_need(_identity(clock)==_identity(clocks[k]),'GENESIS_LOADER_DUPLICATE_CLOCK_CONFLICT')
        else:clocks[k]=clock
    return clocks

def _calendar(root,name,pin):
    from src.production.structure.formal_native_fx_calendar import NativeFXCalendarEvidence
    _need(type(name)is str and re.fullmatch(r'calendar-[A-Za-z0-9_-]{1,72}\.json',name),
          'GENESIS_LOADER_NATIVE_CALENDAR_FILENAME')
    return NativeFXCalendarEvidence(_registered(root,name,pin,tr.MAX_REVIEW),pin)

def prepare_actual_genesis_scope(root,asset_id,pin,archive,*,analysis_at,stack,state_db=None):
    """Build only current, independently sourced typed genesis input arguments.

    An expired registered inception review is not today's review: no historical
    scan is run. Without current qualification caller retains ordinary rolling
    route/UNKNOWN. Existing no-quote official source and pinned complete clocks
    can establish current scope even if there are no candidate trade requests.
    """
    from src.production.data.pipeline import load_config
    from src.production.__main__ import rule_hash
    registration=pin['genesis'];validate_genesis_registration(asset_id,registration)
    raw=_registered(root,registration['file'],registration['sha256'],1024*1024)
    evidence=OfficialMarketInceptionEvidence(raw,registration['sha256'])
    x=_parse(evidence);now=_clock(analysis_at)
    _need(x['instrument_id']==asset_id,'GENESIS_LOADER_ASSET_SCOPE')
    if _clock(x['decision_at'])!=now:return None
    db=tr.private_file(root,'source.sqlite');regpath=tr.private_file(root,'registry.sqlite')
    for p in (db,regpath):
        _need(not any(Path(str(p)+s).exists() or Path(str(p)+s).is_symlink() for s in ('-wal','-shm','-journal')),
              'GENESIS_LOADER_IMMUTABLE_SOURCE_SIDECAR')
    canonical=[a for a in load_config()[0]['instruments'] if a['instrument_id']==asset_id]
    native=x['schema']==NATIVE_SCHEMA
    cal=_calendar(root,pin['calendar_file'],pin['calendar_sha256']) if native else None
    _need(len(canonical)==1 and ((native and canonical[0].get('asset_class')=='FX'
          and x['historical_calendar_sha256']==cal.independently_registered_sha256)
          or (not native and 'calendar_file' not in pin and canonical[0].get('asset_class')=='CRYPTO_SPOT'
          and x['source_id']=='binance_spot_rest')), 'GENESIS_LOADER_OFFICIAL_SOURCE_UNSUPPORTED')
    # No path packet or quote required. The same originally approved source
    # resolver independently supplies all four periods and metadata.
    tf=sorted(canonical[0]['required_execution'])[0]
    market=_clock(x['market_as_of'])
    request=ActualAttentionRequest(db,x['source_snapshot_id'],asset_id,tf,market,now)
    genesis=verify_actual_official_genesis(request,evidence,native_calendar=cal)
    _need(genesis.get('status')=='ACTUAL_OFFICIAL_GENESIS_PRE_WARMUP_BOUND_VERIFIED'
          and genesis.get('source_authority_verified') is True,'GENESIS_LOADER_ACTUAL_OFFICIAL_ROOT_UNVERIFIED')
    frames,source,_=_approved_current_source(request,market,now,lambda *a,**k:None,native_calendar=cal)
    _need(source==x['source_id'] and historical_prefix_digests(frames,market)==genesis['source_prefix_digests']
          and _availability_digests(frames,market,now)==genesis['source_availability_digests'],'GENESIS_LOADER_APPROVED_SOURCE_CHANGED')
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as conn:
        row=conn.execute('SELECT metadata_json FROM instruments WHERE snapshot_id=? AND instrument_id=?',(request.snapshot_id,asset_id)).fetchone()
        _need(row is not None,'GENESIS_LOADER_SOURCE_METADATA_MISSING');asset=json.loads(row[0])
    _need(all(asset.get(k)==v for k,v in canonical[0].items()),'GENESIS_LOADER_CANONICAL_ASSET_SCOPE')
    group=GenesisSourceGroup(asset,registration['logical_snapshot_id'],rule_hash(),now,market,frames,
                             request.snapshot_id,db,cal)
    fraw=_registered(root,pin['file'],pin['sha256'],tr.MAX_REVIEW)
    fresh=CurrentFreshnessEvidence(fraw,pin['sha256']);f=verify_actual_current_freshness(request,fresh,native_calendar=cal)
    _need(f.get('source_authority_verified') is True and f.get('actual_latest_market_verified') is True
          and _clock(f['market_as_of'])==market and _clock(f['analysis_at'])==now,'GENESIS_LOADER_ACTUAL_FRESHNESS_UNKNOWN')
    fr=parse_registered(fresh)
    _need(fr['source_prefix_digests']==genesis['source_prefix_digests'] and
          fr['source_availability_digests']==genesis['source_availability_digests'],'GENESIS_LOADER_FRESHNESS_SOURCE_MISMATCH')
    scoped={n:p for n,p in archive.items() if p.asset==asset and p.db_path==db and
            p.universe.root.snapshot_id==group.snapshot_id and p.universe.root.rules_hash==group.rules_hash}
    expected=_required(frames,asset,genesis,now)
    reg=ZoneRegistry.__new__(ZoneRegistry);reg.path=regpath
    conn=stack.enter_context(closing(sqlite3.connect(regpath.as_uri()+'?mode=ro',uri=True)))
    conn.row_factory=sqlite3.Row;conn.execute('PRAGMA query_only=ON');reg.db=conn
    clocks=_collect_complete_clocks(group,scoped,expected,registration,root,reg,state_db)
    # The fixed evaluator independently enumerates the entire official
    # genesis requirement set once, then invokes the existing typed slot
    # selector on this exact source. No caller-supplied requirement/result
    # object or callback, and no duplicate full history enumeration.
    from .current_v2_genesis_contexts import V2GenesisAssetInputs,V2GenesisSlotInputSource
    slot_source=V2GenesisSlotInputSource(group,scoped,root,pin.get('pa_slots',{}),fresh)
    return V2GenesisAssetInputs(frames,asset,group.snapshot_id,request,evidence,fresh,clocks,
                                slot_input_source=slot_source,native_calendar=cal)
