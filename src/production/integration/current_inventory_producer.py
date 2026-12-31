"""Actual current private inventory orchestration (never a path-packet union).

A separate registered current review is required before reopening existing
formal path evidence. Read original approved SQLite/source/clocks via the
ordinary typed loader. Current freshness and historical candidate requirements
are independently recomputed; neither proves a complete active-event seed.
Only a complete independently rebuilt VerifiedAssetContexts can proceed
to the original frozen runner. Missing implementation/evidence is UNKNOWN.
"""
from contextlib import ExitStack
from dataclasses import dataclass
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import re,sqlite3
import pandas as pd
from . import formal_v2_transport as transport,runner
from .pa_adapter import historical_prefix_digests
from .formal_v2_clock import V2SnapshotClockEvidence
from src.production.structure.formal_replay import _availability_digests
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest
from src.research_simplified.hybrid_personal_formal_a_board import CurrentAssetEvaluation,CurrentInventory,_scope_allowed,roster_rows

SCHEMA='GDT_PRIVATE_CURRENT_INVENTORY_TRUST_V1'
TRUST='current-inventory-trust.json'
SHA=re.compile(r'[a-f0-9]{64}\Z')
NAME=re.compile(r'freshness-[AGR][0-9]{2}\.json\Z')
REASON=re.compile(r'[A-Z0-9_:,]{1,160}\Z')
LANE='PRIVATE_CURRENT_PRODUCT'

def _need(ok,reason):
    if not ok:raise ValueError(reason)
def _clock(x):
    t=pd.Timestamp(x)
    _need(t.tzinfo is not None and not pd.isna(t),'FORMAL_A_CURRENT_CLOCK_INVALID')
    return t.tz_convert('UTC')
def _reason(e):
    msg=str(e)
    return msg if REASON.fullmatch(msg) else 'FORMAL_A_CURRENT_EVIDENCE_REJECTED:'+type(e).__name__.upper()

def _current_trust(root,assets):
    # Separate owner/reviewer registration, not manifest or path self-pin.
    if not (root/TRUST).exists():return {}
    x=transport._json(transport._read(root,TRUST,1024*1024),1024*1024)
    _need(type(x)is dict and set(x)=={'schema','assets'} and x['schema']==SCHEMA and type(x['assets'])is dict,'FORMAL_A_CURRENT_TRUST_SHAPE')
    out={}
    for a,row in x['assets'].items():
        _need(re.fullmatch(r'[AGR][0-9]{2}',a) and type(row)is dict and {'file','sha256'}<=set(row)<={'file','sha256','pa_slots','genesis','calendar_file','calendar_sha256'}
              and (('calendar_file' in row)==('calendar_sha256' in row))
              and row['file']==f'freshness-{a}.json' and NAME.fullmatch(row['file']) and SHA.fullmatch(row['sha256']),'FORMAL_A_CURRENT_TRUST_SCOPE')
        if 'calendar_file' in row:
            _need(type(row['calendar_file'])is str and re.fullmatch(r'calendar-[A-Za-z0-9_-]{1,72}\.json',row['calendar_file'])
                  and type(row['calendar_sha256'])is str and SHA.fullmatch(row['calendar_sha256']),'FORMAL_SOURCE_NATIVE_CALENDAR_TRUST_SCOPE')
        if 'pa_slots' in row:
            _need(type(row['pa_slots'])is dict and all(SHA.fullmatch(k) for k in row['pa_slots']), 'FORMAL_A_PA_SLOT_INDEX_SHAPE')
        if 'genesis' in row:
            from .current_genesis_input_loader import validate_genesis_registration
            validate_genesis_registration(a,row['genesis'])
        if a in assets:out[a]=row
    return out

@dataclass(frozen=True)
class _Group:
    asset:dict
    snapshot_id:str
    rules_hash:str
    decision_at:object
    market_as_of:object
    requests:tuple
    primary:object
    frames:dict
    source_snapshot_id:str|None=None

def _decision(ev):
    return _clock(ev.as_of if ev.strategy=='PA' else ev.request.cutoff)
def _market(ev):
    # Match actual kernel source readback contracts: PA uses the common
    # approved prefix's latest close across all four periods; a G request
    # carries its explicit approved source market cutoff. Never trim H4 to
    # the D1 signal/execution close or infer the current quote time from it.
    latest=max(_clock(frame.index[-1]) for frame in ev.frames.values())
    if ev.strategy=='PA':return latest
    cut=_clock(ev.request.market_as_of)
    _need(latest<=cut,'FORMAL_A_CURRENT_SOURCE_MARKET_PREFIX_CONFLICT')
    return cut

def _group(requests,now):
    """Exact same-source decision batch. Different event roots are retained,
    never rebound to create inventory identities. Scope prefix and revision
    bytes must be consistent even when a D1 request has an older market cut.
    Latest independently approved frame is subsequently freshness-verified.
    """
    _need(bool(requests),'FORMAL_A_CURRENT_REQUEST_GROUP_EMPTY')
    first=requests[0];aid=first.universe.root.instrument_id
    _need(all(type(ev)is transport.PreparedRequest and ev.synthetic is False and ev.universe.root.lane=='ACTUAL_REVIEW_ONLY' and
        ev.universe.root.instrument_id==aid and ev.asset==first.asset and ev.db_path==first.db_path and
        ev.current_source_snapshot_id==first.current_source_snapshot_id and ev.universe.root.snapshot_id==first.universe.root.snapshot_id and
        ev.universe.root.rules_hash==first.universe.root.rules_hash and
        _decision(ev)==now and _market(ev)<=now for ev in requests),'FORMAL_A_CURRENT_REQUEST_GROUP_CONFLICT')
    # Logical audit/event snapshot identifies the original strategy runner;
    # the physical approved DB snapshot is separately bound by every actual
    # readback and used only for source/freshness. Never relabel either.
    snapshot=first.universe.root.snapshot_id;source_snapshot=first.current_source_snapshot_id;rules=first.universe.root.rules_hash
    _need(isinstance(snapshot,str) and bool(snapshot) and isinstance(source_snapshot,str) and bool(source_snapshot) and SHA.fullmatch(rules),'FORMAL_A_CURRENT_SOURCE_SCOPE')
    primary=max(requests,key=_market);market=_market(primary)
    _need(aid==primary.asset.get('instrument_id'),'FORMAL_A_CURRENT_SOURCE_SCOPE')
    for ev in requests:
        t=_market(ev)
        _need(set(ev.frames)==set(primary.frames),'FORMAL_A_CURRENT_PREFIX_PERIODS')
        prefix={tf:f.loc[f.index<=t] for tf,f in primary.frames.items()}
        _need(all(len(ev.frames[tf])==len(f) for tf,f in prefix.items()) and
            historical_prefix_digests(prefix,t)==historical_prefix_digests(ev.frames,t) and
            _availability_digests(prefix,t,now)==_availability_digests(ev.frames,t,now),'FORMAL_A_CURRENT_PREFIX_CONFLICT')
    return _Group(primary.asset,snapshot,rules,now,market,tuple(requests),primary,primary.frames,source_snapshot)

def _catalog_clocks(group,history=()):
    """Only independently pinned typed clocks read by actual loader. A path
    collection is not exhaustive: require exact canonical last 32 closed bars
    in every execution timeframe before passing to the actual enum verifier.
    """
    expected=set()
    for tf in group.asset.get('required_execution',()):
        f=group.frames.get(tf);_need(f is not None and len(f)>=32,'FORMAL_A_HISTORICAL_CATALOG_WARMUP_MISSING')
        expected.update((tf,_clock(t).isoformat()) for t in f.index[-32:])
    _need(bool(expected),'FORMAL_A_HISTORICAL_CATALOG_SCOPE_MISSING')
    clocks={}
    def binding(c):
        return (c.universe.proof_digest,c.independently_registered_review_sha256,c.source_snapshot_id,
                c.registry_scope,str(c.db_path),_clock(c.decision_at),
                None if c.native_calendar is None else c.native_calendar.independently_registered_sha256)
    for ev in tuple(group.requests)+tuple(history):
        if ev.strategy=='PA':values=(ev.historical.prior_clock,ev.historical.signal_clock)
        else:values=(ev.request.zone.clock,ev.request.obstacles.clock,ev.request.quote.confirmation_clock)
        for c in values:
            if type(c)is not V2SnapshotClockEvidence:continue
            root=c.universe.root
            key=(root.execution_timeframe,_clock(root.market_as_of).isoformat())
            if key not in expected:continue
            _need(root.instrument_id==group.asset['instrument_id'] and root.snapshot_id==group.snapshot_id and root.rules_hash==group.rules_hash and root.lane=='ACTUAL_REVIEW_ONLY','FORMAL_A_HISTORICAL_CATALOG_CLOCK_SCOPE')
            if key in clocks:_need(binding(clocks[key])==binding(c),'FORMAL_A_HISTORICAL_CATALOG_CLOCK_CONFLICT')
            else:clocks[key]=c
    _need(set(clocks)==expected,'FORMAL_A_HISTORICAL_CATALOG_CLOCKS_INCOMPLETE')
    return clocks

def _freshness(group,root,pin):
    raw=transport._read(root,pin['file'],transport.MAX_REVIEW)
    _need(sha256(raw).hexdigest()==pin['sha256'],'FORMAL_A_CURRENT_FRESHNESS_PIN_MISMATCH')
    from src.production.structure.formal_current_freshness import CurrentFreshnessEvidence,verify_actual_current_freshness
    e=group.primary;q=ActualAttentionRequest(e.db_path,group.source_snapshot_id,group.asset['instrument_id'],e.universe.root.execution_timeframe,group.market_as_of,group.decision_at)
    evidence=CurrentFreshnessEvidence(raw,pin['sha256'])
    verdict=verify_actual_current_freshness(q,evidence,native_calendar=e.native_calendar)
    if (verdict.get('source_authority_verified') is not True or verdict.get('actual_latest_market_verified') is not True or verdict.get('M5')!='LOCKED'):
        raise ValueError(verdict.get('status') or 'FORMAL_A_CURRENT_FRESHNESS_UNKNOWN')
    _need(_clock(verdict['analysis_at'])==group.decision_at and _clock(verdict['market_as_of'])==group.market_as_of,'FORMAL_A_CURRENT_FRESHNESS_CLOCK_MISMATCH')
    # Freshness verifier independently reopened the same immutable raw DB;
    # also bind the read-back review's exact prefix/revision to our frames.
    record=transport._json(raw,transport.MAX_REVIEW)
    _need(record['source_prefix_digests']==historical_prefix_digests(group.frames,group.market_as_of)
          and record['source_availability_digests']==_availability_digests(group.frames,group.market_as_of,group.decision_at),
          'FORMAL_A_CURRENT_FRESHNESS_PREFIX_MISMATCH')
    return evidence

def _run_verified(group,contexts,*,synthetic=False):
    """Same original typed runner in both lanes. Synthetic rehearsal never
    yields an actual-current source or eligibility. Production callers reach
    this only after actual independent current/lifecycle verification above.
    """
    _need(type(contexts)is runner.VerifiedAssetContexts,'FORMAL_A_CURRENT_VERIFIED_CONTEXT_REQUIRED')
    r=runner.orchestrate_verified_asset(group.asset,group.frames,snapshot_id=group.snapshot_id,
        cutoff=group.decision_at,rules_hash=group.rules_hash,contexts=contexts,synthetic_fixture=synthetic)
    rev=r.get('independent_runtime_inventory')or{}
    _need(r.get('status')=='COMPLETED' and r.get('synthetic_fixture') is synthetic and all(r.get(m+'_analysis_completed') is True for m in ('pa','g'))
          and (synthetic or (r.get('formal_replay_verified') is True and rev.get('formal_replay_verified') is True and rev.get('live_inventory_ready') is True)),
          'FORMAL_A_CURRENT_ORIGINAL_RUNNER_INCOMPLETE')
    return CurrentAssetEvaluation(group.asset,group.snapshot_id,group.decision_at,group.market_as_of,not synthetic,r)

def produce_actual_current_inventory(directory,*,assets,analysis_at,prior_state_db=None):
    """Fixed actual callable from shared cloud/Mac current-A consumer.
    No path dispatcher or B recalculation here. VerifiedAssetContexts is
    never deserialized or inferred from the request list, and an absent
    initial lifecycle seed is NOT treated as an empty inventory.
    """
    now=_clock(analysis_at);wanted=tuple(assets);assets=set(wanted);out=[];bad={}
    if len(wanted)!=len(assets) or not _scope_allowed(assets,{a['instrument_id']:a for a in roster_rows()}):
        return CurrentInventory(LANE,now,(),tuple((a,'FORMAL_A_AUTHORIZED_SCOPE_INVALID_OR_FROZEN') for a in sorted(assets)))
    try:
        root=transport.private_dir(Path(directory));pins=_current_trust(root,assets)
        if not pins:
            return CurrentInventory(LANE,now,(),tuple((a,'FORMAL_A_CURRENT_TRUST_NOT_REGISTERED') for a in sorted(assets)))
        path_trust=root/'trust.json'
        if path_trust.exists() or path_trust.is_symlink():
            trust=transport._read(root,'trust.json',transport.MAX_REVIEW);x=transport._json(trust,transport.MAX_REVIEW)
            _need(type(x)is dict and set(x)=={'schema','requests'} and x['schema']==transport.TRUST_SCHEMA and type(x['requests'])is dict,'FORMAL_A_PATH_TRUST_SHAPE')
        else:
            # A current official genesis may independently prove no born
            # candidates. Missing trade registry cannot manufacture a path;
            # any born slot requiring actual packets remains unresolved.
            trust=None;x={'requests':{}}
        # Keep each actual read-only registry alive until independent history
        # computations and the original runner finish. No dispatch replay.
        with ExitStack() as stack:
            candidates=defaultdict(list);archive=defaultdict(dict)
            for name in sorted(x['requests']):
                pin=x['requests'][name]
                if isinstance(pin,dict) and isinstance(pin.get('reviews'),dict) and set(pin['reviews'])=={'completion'}:continue
                try:
                    e=stack.enter_context(transport.load_actual_evidence(root,name,trust_bytes=trust,analysis_at=now,assets=set(pins),raw_state_db=prior_state_db))
                    a=e.universe.root.instrument_id
                    if a in pins:
                        archive[a][name]=e
                        if _decision(e)==now:candidates[a].append(e)
                except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,OSError,sqlite3.Error):continue
            for a in sorted(assets):
                try:
                    _need(a in pins,'FORMAL_A_CURRENT_TRUST_NOT_REGISTERED')
                    if 'genesis' in pins[a]:
                        from .current_genesis_input_loader import prepare_actual_genesis_scope
                        source=prepare_actual_genesis_scope(root,a,pins[a],archive[a],analysis_at=now,stack=stack,state_db=prior_state_db)
                        if source is not None:
                            from .current_v2_genesis_contexts import evaluate_actual_v2_genesis_asset,V2VerifiedGenesisAssetEvaluation
                            from src.production.__main__ import rule_hash
                            prior_v2=None
                            if prior_state_db is not None:
                                from src.production.lifecycle.formal_v2_inventory_state import load_v2_seed_reference
                                prior_v2=load_v2_seed_reference(prior_state_db,a)
                            g=evaluate_actual_v2_genesis_asset(source.frames,source.asset,snapshot_id=source.snapshot_id,cutoff=now,
                                rules_hash=rule_hash(),
                                genesis_request=source.genesis_request,genesis_evidence=source.genesis_evidence,
                                freshness_evidence=source.freshness_evidence,catalog_clocks=source.catalog_clocks,slot_inputs=source.slot_inputs,
                                slot_input_source=source.slot_input_source,native_calendar=source.native_calendar,
                                prior_v2_seed_reference=prior_v2)
                            ev=g.get('actual_evaluation')
                            _need(g.get('status')=='ACTUAL_V2_GENESIS_ASSET_EVALUATED' and type(ev)is V2VerifiedGenesisAssetEvaluation,
                                  g.get('reason') or 'FORMAL_A_ACTUAL_GENESIS_EVALUATION_UNVERIFIED')
                            out.append(ev)
                            continue
                    group=_group(candidates[a],now)
                    freshness=_freshness(group,root,pins[a])
                    scoped={n:e for n,e in archive[a].items() if e.asset==group.asset and e.db_path==group.primary.db_path
                            and e.universe.root.snapshot_id==group.snapshot_id and e.universe.root.rules_hash==group.rules_hash
                            and _decision(e)<=now}
                    clocks=_catalog_clocks(group,tuple(scoped.values()))
                    from .historical_inventory_v2 import enumerate_actual_v2_requirements
                    requirements=enumerate_actual_v2_requirements(group.frames,group.asset,snapshot_id=group.snapshot_id,
                        cutoff=group.decision_at,rules_hash=group.rules_hash,catalog_clocks=clocks)
                    _need(isinstance(requirements,dict) and requirements.get('requirements_verified') is True,'FORMAL_A_V2_HISTORICAL_REQUIREMENTS_INCOMPLETE')
                    # The actual independent lifecycle assembler must replay
                    # all requirements and the independently proved earlier
                    # active seed, then create real contexts. No caller flags
                    # or request-union substitute. Currently not implemented.
                    try:
                        from .current_inventory_contexts import build_verified_current_contexts
                    except ImportError as e:raise ValueError('FORMAL_A_CURRENT_LIFECYCLE_SEED_AND_CONTEXTS_NOT_IMPLEMENTED') from e
                    # Previous checkpoint is only a historical reference.
                    # The current contexts assembler must independently replay
                    # all events/source clocks before it can become a seed.
                    prior=None
                    if prior_state_db is not None:
                        from src.production.lifecycle.formal_current_inventory_state import load_seed_reference
                        prior=load_seed_reference(prior_state_db,a)
                        _need(prior.get('current_verified') is False and prior.get('status')!='FORMAL_STATE_SEED_CORRUPT_OR_UNKNOWN','FORMAL_A_PRIOR_STATE_CORRUPT_OR_UNKNOWN')
                    from .current_inventory_slot_inputs import assemble_slot_inputs
                    slots=assemble_slot_inputs(group,requirements,named_requests=scoped,catalog_clocks=clocks,root=root,
                                               pa_index=pins[a].get('pa_slots',{}),freshness=freshness)
                    ctx=build_verified_current_contexts(group,requirements,asset=group.asset,frames=group.frames,analysis_at=now,
                        slot_inputs=slots,catalog_clocks=clocks,prior_seed_reference=prior)
                    _need(type(ctx)is runner.VerifiedAssetContexts,'FORMAL_A_CURRENT_LIFECYCLE_CONTEXTS_UNPROVED')
                    out.append(_run_verified(group,ctx))
                except ImportError:bad[a]='FORMAL_A_CURRENT_REQUIRED_VERIFIER_NOT_IMPLEMENTED'
                except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,OSError,sqlite3.Error) as e:bad[a]=_reason(e)
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,OSError,sqlite3.Error) as e:
        bad={a:_reason(e) for a in assets}
    return CurrentInventory(LANE,now,tuple(out),tuple(sorted(bad.items())))
