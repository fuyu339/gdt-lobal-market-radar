"""Private ordinary SQLite checkpoints for independently recomputed event inventory.

Do not use persisted JSON as current proof. Actual route always invokes the fixed
in-process current producer; a partial result cannot advance a verified head.
The existing daily-runs.sqlite is already snapshotted/restored by private backup.
"""
from contextlib import closing,contextmanager
from copy import deepcopy
from datetime import datetime,timezone
from hashlib import sha256
import json,os,re,sqlite3,stat
from pathlib import Path
from . import ACTIVE,TERMINAL,_dt,make_event
from .recovery import _frozen_event_error,replay_initial_30,MIN_REPLAY_BARS

SCHEMA='GDT_FORMAL_CURRENT_EVENT_INVENTORY_V1'
ACTUAL='PRIVATE_CURRENT_PRODUCT'
SYNTHETIC='SYNTHETIC_ONLY'
MAX_BYTES=32*1024*1024
SHA=re.compile(r'[a-f0-9]{64}\Z')
CODE=re.compile(r'[A-Z0-9_:,]{1,160}\Z')

def need(ok,reason):
    if not ok:raise ValueError(reason)
def iso(x):return _dt(x).astimezone(timezone.utc).isoformat(timespec='microseconds')
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
def digest(x):return sha256(canonical(x)).hexdigest()
def nonempty(x):return isinstance(x,str) and bool(x.strip())
def reason(e):
    s=str(e);return s if CODE.fullmatch(s) else 'FORMAL_EVENT_STATE_VALIDATION_FAILED:'+type(e).__name__.upper()
def _db(path):
    p=Path(path);need(p.is_absolute() and p==p.resolve() and p.name=='daily-runs.sqlite' and not any(x.is_symlink()for x in (p,*p.parents)),'FORMAL_STATE_PRIVATE_DB_PATH')
    need(not any((x/'.git').is_file() or ((x/'.git').is_dir() and any((x/'.git').iterdir())) for x in p.parents),'FORMAL_STATE_PRIVATE_OUTSIDE_REPO')
    d=p.parent.stat();s=p.lstat();need(stat.S_ISDIR(d.st_mode) and d.st_uid==os.getuid() and stat.S_IMODE(d.st_mode)==0o700 and stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o600,'FORMAL_STATE_PRIVATE_DB_MODE')
    for suffix in ('-wal','-shm','-journal'):
        q=Path(str(p)+suffix)
        if q.exists()or q.is_symlink():
            x=q.lstat();need(stat.S_ISREG(x.st_mode) and x.st_uid==os.getuid() and x.st_nlink==1 and stat.S_IMODE(x.st_mode)==0o600,'FORMAL_STATE_PRIVATE_DB_SIDECAR')
    return p

DDL='''CREATE TABLE IF NOT EXISTS formal_inventory_checkpoint_v1(
 lane TEXT NOT NULL, instrument_id TEXT NOT NULL, decision_at TEXT NOT NULL,
 payload TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
 PRIMARY KEY(lane,instrument_id,decision_at), UNIQUE(lane,instrument_id,payload_sha256));
CREATE TABLE IF NOT EXISTS formal_inventory_observation_v1(
 lane TEXT NOT NULL,instrument_id TEXT NOT NULL,decision_at TEXT NOT NULL,
 status TEXT NOT NULL,reason TEXT NOT NULL,retained_head_sha256 TEXT,
 observation_sha256 TEXT NOT NULL PRIMARY KEY);'''
@contextmanager
def _connection(path):
    p=_db(path)
    with closing(sqlite3.connect(p.as_uri()+'?mode=rw',uri=True,timeout=5))as db:
        db.execute('PRAGMA synchronous=FULL');db.execute('PRAGMA trusted_schema=OFF')
        db.executescript(DDL)
        with db:
            db.execute('BEGIN IMMEDIATE');yield db

def _read_head(db,lane,asset):
    row=db.execute('SELECT decision_at,payload,payload_sha256 FROM formal_inventory_checkpoint_v1 WHERE lane=? AND instrument_id=? ORDER BY decision_at DESC LIMIT 1',(lane,asset)).fetchone()
    if row is None:return None,None
    _,raw,got=row;p=json.loads(raw)
    need(sha256(raw.encode()).hexdigest()==got and canonical(p)==raw.encode() and p['schema']==SCHEMA and p['lane']==lane and p['instrument_id']==asset and p['decision_at']==row[0],'FORMAL_STATE_HEAD_INTEGRITY_MISMATCH')
    return p,got

def load_seed_reference(path,asset):
    """Stored historical seed only, never a current or independently verified source.
    No caller may use this function to mark current inventory complete. Cross-day
    actual source/current producer must be rerun before admission or update.
    """
    p=_db(path)
    with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=5))as db:
        db.execute('PRAGMA query_only=ON')
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='formal_inventory_checkpoint_v1'").fetchone():return {'status':'FORMAL_STATE_SEED_MISSING','current_verified':False,'payload':None}
        try:head,pin=_read_head(db,ACTUAL,asset)
        except (ValueError,TypeError,KeyError,sqlite3.Error):return {'status':'FORMAL_STATE_SEED_CORRUPT_OR_UNKNOWN','current_verified':False,'payload':None}
    return {'status':'FORMAL_STATE_PRIOR_CHECKPOINT_NEEDS_INDEPENDENT_REPLAY' if head else 'FORMAL_STATE_SEED_MISSING','current_verified':False,'payload':head,'payload_sha256':pin}

def _event(e,asset,tf,latest):
    need(type(e)is dict and e.get('instrument_id')==asset and e.get('timeframe')==tf and e.get('technical_only') is True and e.get('actual_fill')is None and e.get('actual_pnl')is None,'FORMAL_STATE_EVENT_SCOPE_OR_LANE')
    need(e.get('status') in (ACTIVE-{'UNKNOWN','PATH_UNKNOWN'})|TERMINAL and type(e.get('version'))is int and e['version']>0 and nonempty(e.get('zone_id')),'FORMAL_STATE_EVENT_STATE_OR_VERSION')
    need(type(e.get('frozen'))is dict and type(e['frozen'].get('zone_version'))in (int,str) and bool(e['frozen']['zone_version']),'FORMAL_STATE_ORIGINAL_ZONE_VERSION_MISSING')
    need(type(e.get('historical_freeze'))is dict and _frozen_event_error(e) is None and SHA.fullmatch(e['historical_freeze']['frozen_birth_binding_sha256']),'FORMAL_STATE_EVENT_ORIGINAL_FREEZE_MISSING')
    need(all(nonempty(e['historical_freeze'].get(x)) for x in ('frozen_snapshot_id','frozen_evidence_id','frozen_data_snapshot_id','frozen_data_evidence_id','strategy_evidence_id')),'FORMAL_STATE_EVENT_ORIGINAL_RECEIPT_MISSING')
    original=make_event(instrument=e['instrument_id'],timeframe=e['timeframe'],zone_id=e['zone_id'],strategy=e['strategy'],direction=e['direction'],signal_time=e['signal_time'],frozen=e['frozen'],ttl=e['ttl'])
    need(e.get('event_id')==original['event_id'],'FORMAL_STATE_EVENT_CANONICAL_ID_MISMATCH')
    born,last=iso(e['signal_time']),iso(e['last_bar_time']);need(born<=last<=latest and (e['status'] in TERMINAL or last==latest),'FORMAL_STATE_EVENT_STALE_OR_FUTURE')
    need(type(e.get('age'))is int and type(e.get('confirmed_age'))is int and e['age']>=0 and e['confirmed_age']>=0 and type(e.get('history'))is list,'FORMAL_STATE_EVENT_HISTORY_MISSING')
    need(not (e['status'] in ACTIVE and e['confirmed_age']>=6),'FORMAL_STATE_SIX_BAR_CENSORED_EVENT_NOT_CURRENT')
    return e

def _payload(lane,asset,snapshot,decision,market,period_receipts,required,*,runtime_binding):
    """Input only from the actual original runner or explicit synthetic rehearsal."""
    need(nonempty(asset) and nonempty(snapshot) and type(period_receipts)is dict and set(period_receipts)==set(required) and bool(required) and set(required)<={'D1','H4'},'FORMAL_STATE_PERIOD_RECEIPTS_INCOMPLETE')
    decision,market=iso(decision),iso(market);need(market<=decision,'FORMAL_STATE_DECISION_CLOCK_INVALID')
    events={};rules=set();receipts={}
    for tf,r in sorted(period_receipts.items()):
        need(type(r)is dict and r.get('status')=='COMPLETED' and r.get('technical_only')is True and r.get('instrument_id')==asset and r.get('timeframe')==tf and iso(r['cutoff'])==decision and r.get('verified_replayed_bars')==MIN_REPLAY_BARS and r.get('required_bars')==MIN_REPLAY_BARS and SHA.fullmatch(r.get('evidence_sha256')or'') and r.get('gap')is None,'FORMAL_STATE_PERIOD_REPLAY_NOT_COMPLETE')
        rule=r.get('rules_hash');need(nonempty(rule),'FORMAL_STATE_RULES_HASH_MISSING');rules.add(rule)
        steps=r.get('step_receipts');need(type(steps)is list and len(steps)==MIN_REPLAY_BARS and all(s.get('status')=='COMPLETED' and all(nonempty(s.get(k))for k in ('snapshot_id','evidence_id','prefix_sha256')) for s in steps),'FORMAL_STATE_PERIOD_STEP_RECEIPTS_MISSING')
        times=[iso(s['as_of'])for s in steps];need(times==sorted(set(times))and times[-1]<=market,'FORMAL_STATE_PERIOD_REPLAY_CLOCK_MISMATCH')
        need(type(r.get('events'))is list,'FORMAL_STATE_EVENT_INVENTORY_MISSING')
        for e in r['events']:
            _event(e,asset,tf,times[-1]);eid=e['event_id'];need(eid not in events,'FORMAL_STATE_DUPLICATE_EVENT_ID');events[eid]=deepcopy(e)
        receipts[tf]=deepcopy(r)
    need(len(rules)==1,'FORMAL_STATE_RULES_SCOPE_CONFLICT');rule=next(iter(rules))
    if lane==ACTUAL:need(SHA.fullmatch(rule) is not None,'FORMAL_STATE_ACTUAL_RULES_PIN_INVALID')
    return {'schema':SCHEMA,'lane':lane,'instrument_id':asset,'source_snapshot_id':snapshot,'decision_at':decision,'market_as_of':market,'rules_hash':rule,'period_receipts':receipts,'runtime_binding_sha256':runtime_binding,'events':events,'prior_checkpoint_sha256':None}

def _actual_payload(ev,now):
    from src.research_simplified.hybrid_personal_formal_a_board import CurrentAssetEvaluation
    need(type(ev)is CurrentAssetEvaluation and ev.current_market_verified is True and iso(ev.decision_at)==iso(now),'FORMAL_STATE_ACTUAL_CURRENT_EVALUATION_REQUIRED')
    r=ev.runtime;a=ev.asset;rev=r.get('independent_runtime_inventory')or{};rp=r.get('causal_replay')or{}
    need(r.get('status')=='COMPLETED' and r.get('synthetic_fixture') is False and r.get('instrument_id')==a['instrument_id'] and r.get('snapshot_id')==ev.snapshot_id and r.get('formal_replay_verified') is True and rev.get('formal_replay_verified')is True and rev.get('live_inventory_ready')is True and all(r.get(m+'_analysis_completed')is True for m in ('pa','g')) and rp.get('status')=='COMPLETED','FORMAL_STATE_ACTUAL_INVENTORY_NOT_INDEPENDENTLY_COMPLETE')
    # Bind original verified scope and replay receipt, not loose plan fields.
    return _payload(ACTUAL,a['instrument_id'],ev.snapshot_id,now,ev.market_as_of,rp['period_receipts'],a['required_execution'],runtime_binding=digest({'independent_runtime_inventory':rev,'causal_replay':rp,'snapshot_id':r['snapshot_id']}))

def _observation(db,lane,asset,decision,status,why,head):
    q={'lane':lane,'instrument_id':asset,'decision_at':decision,'status':status,'reason':why,'retained_head_sha256':head}
    db.execute('INSERT OR IGNORE INTO formal_inventory_observation_v1 VALUES(?,?,?,?,?,?,?)',(lane,asset,decision,status,why,head,digest(q)))
    return q

def _merge(head,new):
    if head is None:return new
    need(head['rules_hash']==new['rules_hash'] and set(head['period_receipts'])==set(new['period_receipts']),'FORMAL_STATE_PRIOR_RULE_SCOPE_REVIEW_REQUIRED')
    # Rechecked complete current source replay may not silently lose unresolved
    # older active events. Exact historical frozen state and complete history
    # prefix survive across windows. Omitted terminal events remain archived.
    for eid,old in head['events'].items():
        cur=new['events'].get(eid)
        if cur is None:
            need(old['status'] in TERMINAL,'FORMAL_STATE_OLDER_ACTIVE_EVENT_REPLAY_REQUIRED');new['events'][eid]=deepcopy(old);continue
        need(old['historical_freeze']==cur['historical_freeze'] and old['frozen']==cur['frozen'] and old['version']==cur['version'] and old['zone_id']==cur['zone_id'],'FORMAL_STATE_ORIGINAL_EVENT_VERSION_OR_FREEZE_CHANGED')
        need(iso(old['last_bar_time'])<=iso(cur['last_bar_time']) and old['age']<=cur['age'] and cur['history'][:len(old['history'])]==old['history'],'FORMAL_STATE_EVENT_HISTORY_REGRESSED')
        if old['status'] in TERMINAL:need(cur==old,'FORMAL_STATE_TERMINAL_EVENT_NOT_REOPENED')
    return new

def _save(db,p):
    lane,asset,at=p['lane'],p['instrument_id'],p['decision_at'];head,pin=_read_head(db,lane,asset)
    if head:
        if at==head['decision_at']:
            p['prior_checkpoint_sha256']=head['prior_checkpoint_sha256'];p=_merge(head,p)
            need(digest(p)==pin,'FORMAL_STATE_SAME_CLOCK_DIFFERENT_EVIDENCE')
            return _observation(db,lane,asset,at,'ALREADY_CHECKPOINTED','EXACT_SAME_VERIFIED_INVENTORY',pin)
        need(at>head['decision_at'],'FORMAL_STATE_PRIOR_DECISION_REPLAY_FORBIDDEN')
    p=_merge(head,p);p['prior_checkpoint_sha256']=pin;raw=canonical(p);need(len(raw)<=MAX_BYTES,'FORMAL_STATE_CHECKPOINT_SIZE_LIMIT')
    ph=sha256(raw).hexdigest();db.execute('INSERT INTO formal_inventory_checkpoint_v1 VALUES(?,?,?,?,?)',(lane,asset,at,raw.decode(),ph))
    return _observation(db,lane,asset,at,'FORMAL_EVENT_INVENTORY_CHECKPOINTED' if lane==ACTUAL else 'SYNTHETIC_EVENT_STATE_CHECKPOINTED','FULL_IN_PROCESS_REPLAY_RECEIPTS',ph)

def produce_and_checkpoint(path,directory,*,assets,analysis_at):
    """Single actual current producer execution. Never accepts result JSON.
    Caller can use the returned inventory once for A-board evaluation; no
    additional live collection or independent replay dispatch occurs here.
    """
    from src.production.integration.current_inventory_producer import produce_actual_current_inventory
    from src.research_simplified.hybrid_personal_formal_a_board import CurrentInventory,CurrentAssetEvaluation
    from src.production.integration.current_v2_genesis_contexts import V2VerifiedGenesisAssetEvaluation
    from . import formal_v2_inventory_state as v2
    wanted=tuple(sorted(set(assets)));now=iso(analysis_at);state_path=_db(path)
    inventory=produce_actual_current_inventory(directory,assets=wanted,analysis_at=analysis_at,prior_state_db=state_path)
    need(type(inventory)is CurrentInventory and inventory.lane==ACTUAL and iso(inventory.decision_at)==now,'FORMAL_STATE_ACTUAL_PRODUCER_LANE_OR_CLOCK')
    observed=[];matches={}
    for e in inventory.evaluations:
        need(type(e) in (CurrentAssetEvaluation,V2VerifiedGenesisAssetEvaluation),'FORMAL_STATE_TYPED_PRODUCER_EVALUATION_REQUIRED')
        a=e.asset['instrument_id'];need(a in wanted and a not in matches,'FORMAL_STATE_PRODUCER_ASSET_SCOPE');matches[a]=e
    with _connection(path)as db:
        for stmt in v2.DDL.split(';'):
            if stmt.strip():db.execute(stmt)
        blockers=dict(inventory.producer_blockers)
        for a in wanted:
            try:
                need(a in matches and a not in blockers,blockers.get(a,'FORMAL_STATE_ACTUAL_INVENTORY_UNKNOWN'))
                item=matches[a]
                if type(item)is V2VerifiedGenesisAssetEvaluation:
                    # A verified V1 head may include different older event
                    # semantics. Migration is not a free reset of that head.
                    need(_read_head(db,ACTUAL,a)[0] is None,'FORMAL_STATE_V1_TO_V2_CONTINUITY_REVIEW_REQUIRED')
                    observed.append(v2._save(db,v2._actual_payload(item,item.asset,now)))
                else:
                    need(v2._head(db,v2.ACTUAL,a)[0] is None,'FORMAL_STATE_V2_TO_V1_CONTINUITY_REVIEW_REQUIRED')
                    observed.append(_save(db,_actual_payload(item,analysis_at)))
            except (ValueError,TypeError,KeyError,AttributeError,OverflowError)as e:
                # Missing today's input must preserve and identify yesterday's
                # V2 head, not silently report an empty V1 history. A corrupt
                # head never becomes eligible; do not prevent other assets'
                # independent observations from being saved.
                v2_row=db.execute('SELECT payload_sha256 FROM formal_v2_inventory_checkpoint_v1 WHERE lane=? AND instrument_id=? ORDER BY decision_at DESC LIMIT 1',(v2.ACTUAL,a)).fetchone()
                if type(matches.get(a))is V2VerifiedGenesisAssetEvaluation or v2_row is not None:
                    try:_,pin=v2._head(db,v2.ACTUAL,a);why=reason(e)
                    except (ValueError,TypeError,KeyError,AttributeError):pin=None;why='V2_STATE_HEAD_CORRUPT'
                    observed.append(v2._observation(db,v2.ACTUAL,a,now,'V2_STATE_UNKNOWN_PRIOR_PRESERVED',why,pin))
                else:
                    try:_,pin=_read_head(db,ACTUAL,a);why=reason(e)
                    except (ValueError,TypeError,KeyError,AttributeError):pin=None;why='FORMAL_STATE_HEAD_CORRUPT'
                    observed.append(_observation(db,ACTUAL,a,now,'FORMAL_EVENT_INVENTORY_UNKNOWN_PRIOR_PRESERVED',why,pin))
    # A candidate whose state checkpoint conflicts with older actual lifecycle
    # history must not be handed to the current A board as a verified survivor.
    allowed={x['instrument_id'] for x in observed if x['status'] in ('FORMAL_EVENT_INVENTORY_CHECKPOINTED','ALREADY_CHECKPOINTED','V2_INVENTORY_CHECKPOINTED','ALREADY_V2_CHECKPOINTED')}
    from dataclasses import replace
    checked=replace(inventory,evaluations=tuple(e for e in inventory.evaluations if e.asset['instrument_id']in allowed),producer_blockers=tuple(sorted({**dict(inventory.producer_blockers),**{x['instrument_id']:x['reason'] for x in observed if x['instrument_id'] not in allowed}}.items())))
    return checked,{'status':'FORMAL_EVENT_INVENTORY_CHECKPOINTED' if len(allowed)==len(wanted) and wanted else 'FORMAL_EVENT_INVENTORY_PARTIAL_OR_UNKNOWN','scope_count':len(wanted),'checkpoint_count':len(allowed),'observations':observed,'M5':'LOCKED'}

def rehearse_checkpoint(path,envelopes,*,asset,snapshot,decision,market):
    """Isolated synthetic test route; cannot write the ACTUAL lane."""
    need(asset.startswith('SYNTHETIC'),'FORMAL_STATE_SYNTHETIC_ASSET_SCOPE');at=iso(decision)
    with _connection(path)as db:
        try:
            receipts={tf:replay_initial_30(env)for tf,env in envelopes.items()}
            p=_payload(SYNTHETIC,asset,snapshot,decision,market,receipts,envelopes,runtime_binding=digest(receipts));return _save(db,p)
        except (ValueError,KeyError,TypeError,AttributeError)as e:
            _,pin=_read_head(db,SYNTHETIC,asset);return _observation(db,SYNTHETIC,asset,at,'SYNTHETIC_STATE_UNKNOWN_PRIOR_PRESERVED',reason(e),pin)
