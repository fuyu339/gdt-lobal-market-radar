"""Prove first trigger for an old, unchanged horizontal V2 original version.

Original frozen G kernel is authoritative. Never re-freeze at current i-1.
An earlier observed trigger blocks current admission until the original event
history is independently reconstructed; current obstacle geometry is never used
to conclude any earlier event's target, confirmation or terminal outcome.
"""
from dataclasses import dataclass,replace
from math import isfinite
import sqlite3
import pandas as pd
from src.production.g import FrozenZone,replay_g
from src.production.structure.formal_obstacle_v2 import PERIODS
from src.production.structure.formal_replay import build_g_zone_archive,build_g_obstacle_archive
from .historical_inventory import CandidateSlot,_digest
from .formal_v2_clock import V2SnapshotClockEvidence,verify_actual_clock
from .gb_actual_phase_v2 import _source_tick

def _utc(v):
    t=pd.Timestamp(v)
    if pd.isna(t) or t.tzinfo is None:raise ValueError('ORIGINAL_G_CLOCK_AWARE')
    return t.tz_convert('UTC')
def _need(ok,code):
    if not ok:raise ValueError(code)
def _base(reason,*,synthetic):
    return {'schema':'GDT_G_FIXED_ORIGINAL_VERSION_REPLAY_V1','status':'UNKNOWN','reason':reason,
            'lane':'SYNTHETIC_ONLY' if synthetic else 'ACTUAL_REVIEW_ONLY','actual_source_verified':False,
            'formal_trade_eligible':None,'formal_exhaustive':False,'live_inventory_ready':False,
            'actual_fill':None,'M5':'LOCKED','zone_archive':None,'obstacle_archive':None,'event':None}

def _slot(slot,bars,f):
    _need(type(slot)is CandidateSlot and slot.method=='G' and slot.rule in ('G1','G2','G3','G4')
          and type(slot.zone_version)is int and slot.zone_version==1
          and slot.direction==('long' if slot.rule in ('G1','G3')else 'short'),'ORIGINAL_G_SLOT_SCOPE')
    i=slot.signal_idx;idx=bars.index
    _need(type(i)is int and type(f)is int and 30<=f<i-1<len(idx)-1 and slot.pattern_start_idx==i
          and isinstance(idx,pd.DatetimeIndex) and idx.tz is not None and idx.is_unique and idx.is_monotonic_increasing
          and _utc(slot.prior_as_of)==_utc(idx[i-1]) and _utc(slot.cutoff)==_utc(idx[i]),'ORIGINAL_G_INITIAL_OR_SIGNAL_SCOPE')
    payload=['G',slot.instrument_id,slot.snapshot_id,slot.timeframe,slot.cutoff,slot.rules_hash,slot.direction,slot.rule,slot.prior_as_of,slot.zone_id,slot.zone_version]
    _need(_digest(payload)==slot.slot_id,'ORIGINAL_G_SLOT_ID_MISMATCH')
    return i

def _trigger_component(slot,bars,zone,obstacles,*,symbol,tick,synthetic):
    """Pure original-kernel prefix comparison. Never certifies source by itself."""
    i=_slot(slot,bars,zone.frozen_idx);role='support' if slot.rule in ('G1','G4')else 'resistance'
    _need(type(zone)is FrozenZone and zone.zone_id==slot.zone_id and zone.version==slot.zone_version and zone.role==role and zone.valid is True and zone.formal_stars in (3.5,4,4.5,5),'ORIGINAL_G_FROZEN_SCOPE')
    _need(type(tick)in(int,float) and isfinite(tick) and tick>0 and all('is_closed'in bars and x in (True,1) for x in bars.iloc[:i+1]['is_closed']),'ORIGINAL_G_COMPLETE_BAR_OR_TICK')
    # For the earlier prefix *only* the original trigger index matters. No
    # current obstacle set is provided and old event state is never inferred.
    previous=replay_g(bars.iloc[:i],zone,(),instrument=symbol,timeframe=slot.timeframe,tick_size=tick,history_complete=True,obstacles_complete=False)[slot.rule]
    out={**_base('ORIGINAL_G_PRIOR_TRIGGER_UNRESOLVED',synthetic=synthetic),'initial_frozen_index':zone.frozen_idx,
         'slot_id':slot.slot_id,'prior_trigger_index':previous.signal_idx}
    if previous.signal_idx is not None:
        return {**out,'reason':'ORIGINAL_G_EARLIER_TRIGGER_EVENT_HISTORY_REQUIRED','earlier_runtime_event_id':previous.event_id,
                'earlier_signal_time':previous.signal_time}
    if not all(previous.gates.get(k)is True for k in ('history','zone','timeframe')) or previous.flags:
        raise ValueError('ORIGINAL_G_PREVIOUS_TRIGGER_DETECTION_INCOMPLETE')
    if previous.status=='EXPIRED' and slot.rule in ('G1','G2') and previous.last_status_idx==zone.frozen_idx+12 and previous.transitions[-1]['reason']=='FIRST_TOUCH_DEADLINE_12_BARS':
        return {**out,'status':'NO_BIRTH_TECHNICALLY_VERIFIED','reason':'ORIGINAL_G_REVERSAL_ALREADY_EXPIRED_WITHOUT_TOUCH','technical_no_birth':True}
    _need(previous.status=='WATCH' and previous.last_status_idx==i-1 and previous.transitions[-1]['reason']=='AWAIT_FIRST_TOUCH_OR_CLOSED_BREAKOUT','ORIGINAL_G_PREVIOUS_TRIGGER_DETECTION_INCOMPLETE')
    # Current signal only uses its own independently reviewed obstacle set.
    current=replay_g(bars.iloc[:i+1],zone,tuple(obstacles),instrument=symbol,timeframe=slot.timeframe,tick_size=tick,history_complete=True,obstacles_complete=True)[slot.rule]
    _need(all(current.gates.get(k)is True for k in ('history','zone','timeframe')),'ORIGINAL_G_CURRENT_TRIGGER_SCOPE')
    if current.signal_idx is None:
        _need(not current.flags and ((current.status=='WATCH' and current.last_status_idx==i and current.transitions[-1]['reason']=='AWAIT_FIRST_TOUCH_OR_CLOSED_BREAKOUT') or (slot.rule in ('G1','G2') and current.status=='EXPIRED' and current.last_status_idx==zone.frozen_idx+12 and current.transitions[-1]['reason']=='FIRST_TOUCH_DEADLINE_12_BARS')),'ORIGINAL_G_CURRENT_TRIGGER_UNKNOWN')
        return {**out,'status':'NO_BIRTH_TECHNICALLY_VERIFIED','reason':'ORIGINAL_G_CURRENT_NO_FIRST_TRIGGER','technical_no_birth':True}
    _need(current.signal_idx==i,'ORIGINAL_G_PRIOR_TRIGGER_CONTRADICTION')
    if slot.rule in ('G1','G2') and current.status=='INVALID' and current.gates.get('trigger')is False:
        return {**out,'status':'NO_BIRTH_TECHNICALLY_VERIFIED','reason':'ORIGINAL_G_FIRST_TOUCH_FAILED_ORIGINAL_CONDITIONS','technical_no_birth':True}
    _need(current.event_id and current.gates.get('trigger')is True and current.gates.get('target')is True and current.status in ('WAIT_CONFIRM','WAIT_RETEST','MISSED','INVALID'),'ORIGINAL_G_CURRENT_TRIGGER_OR_PROTECTION_UNKNOWN')
    return {**out,'status':'CURRENT_FIRST_TRIGGER_VERIFIED','reason':'ORIGINAL_G_FIRST_TRIGGER_AT_CURRENT_SIGNAL','event':current}

def rehearse_fixed_original_version(slot,bars,zone,obstacles,*,symbol,tick):
    """Isolated deterministic fixtures through original kernel; never actual."""
    try:return _trigger_component(slot,bars,zone,obstacles,symbol=symbol,tick=tick,synthetic=True)
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError)as e:return _base(str(e),synthetic=True)

def _old_origin_member(m,slot,root):
    """Admit only the exact version whose native frozen bounds stay constant.

    A dynamic model can be unchanged between its own native closes (e.g.
    a W1 projection across several D1/H4 closes). Source readback separately
    verifies every root's native projected index/role. No dynamically moving
    boundary is fed to the frozen original G kernel.
    """
    _need(m.stable_id==slot.zone_id and m.active is True and type(m.version)is int and m.version==slot.zone_version==1
        and m.role==('support' if slot.rule in ('G1','G4') else 'resistance') and m.conversion is None and m.impulse_origin is None,
        'ORIGINAL_G_UNCHANGED_DIRECTIONAL_FIRST_VERSION_REQUIRED')
    if m.method=='horizontal':
        _need(m.dynamic is None,'ORIGINAL_G_FIXED_HORIZONTAL_FIRST_VERSION_REQUIRED')
    elif m.method in ('trendline','channel'):
        from src.production.structure.formal_obstacle_v2 import DynamicProjection
        d=m.dynamic
        _need(type(d)is DynamicProjection and type(d.recognition)is dict and d.valid(root,m.bounds,m.method)
              and d.model_version==1,'ORIGINAL_G_DYNAMIC_INDEPENDENT_NATIVE_MODEL_REQUIRED')
    else:
        # Density is neutral, Fib adjunct-only. Actual independent impulse
        # role and gap role are not currently proved by the source producer.
        raise ValueError('ORIGINAL_G_AUXILIARY_OR_ADJUNCT_ROLE_NOT_ADMITTED')
    return m

def _raw_member(snapshot,slot):
    m=[v for v in snapshot.universe.members if v.stable_id==slot.zone_id]
    _need(len(m)==1,'ORIGINAL_G_ACTIVE_MEMBER_MISSING_OR_DUPLICATE')
    return _old_origin_member(m[0],slot,snapshot.universe.root)

def _registry_member(snapshot,clock,slot):
    root=snapshot.universe.root
    batch=clock.registry.as_of(clock.registry_scope,root.registry_known_at)
    _need(batch is not None and batch['batch_id']==root.registry_batch_id,'ORIGINAL_G_REGISTRY_ROOT_MISMATCH')
    candidates=[v for v in batch['zones'] if slot.zone_id in v['constituent_ids']]
    _need(len(candidates)==1,'ORIGINAL_G_RAW_FUSED_REGISTRY_MAPPING_UNVERIFIED')
    v=candidates[0]
    _need(v['zone_version']==1 and _utc(v['version_known_at'])==_utc(v['first_known_at']) and clock.registry.get_version(clock.registry_scope,v['zone_id'],1,root.registry_known_at)==v,'ORIGINAL_G_REGISTRY_ORIGINAL_VERSION_UNVERIFIED')
    return v

def _member_binding(m):
    common=(m.stable_id,m.version,m.method,m.period,m.role,m.active,m.bounds,_utc(m.created_at),_utc(m.confirmed_at),_utc(m.known_at),m.stars,m.parent_id)
    if m.method not in ('trendline','channel'):return common
    d=m.dynamic
    # projected_at differs with each execution root; original native index
    # and geometry must not. Every root was independently verified by
    # verify_actual_clock, including exact projection and valid expiry at
    # that root. The stable model/reaction identity cannot be swapped.
    return common+(d.anchors,d.slope,d.intercept_lower,d.intercept_upper,d.projected_idx,
        d.projected_bounds,d.raw_model_digest,d.model_version,_utc(d.expiry_at),
        d.recognition['recognition_sha256'],m.reaction_ids,m.causal_linkage_digest)

def verify_fixed_original_version_replay(slot,frames,clocks,*,initial_as_of,latest_decision_at):
    """Actual typed first admission + every reviewed closed root to signal.

    Requires independently verified previous raw absence and genuine original
    registry genesis. For an unchanged horizontal or unchanged native dynamic
    projection of an old version only, prove no
    unobserved role interruption: registry suffix alone is not sufficient,
    because a zone can disappear/reappear under same material/version.
    Returns technical result and exact original typed archives to callers;
    no independent event continuity or A qualification is issued here.
    """
    try:
        _need(set(frames)==set(PERIODS) and type(clocks)is dict,'ORIGINAL_G_ACTUAL_FRAME_OR_CLOCK_SCOPE')
        bars=frames[slot.timeframe];idx=pd.DatetimeIndex(bars.index).tz_convert('UTC');at=_utc(initial_as_of)
        _need(at in idx and 'bar_start'in bars and 'is_closed'in bars,'ORIGINAL_G_INITIAL_ACTUAL_CLOSED_ROOT_REQUIRED')
        f=int(idx.get_loc(at));i=_slot(slot,bars,f);required=tuple(t.isoformat() for t in idx[f-1:i+1]);_need(set(clocks)==set(required),'ORIGINAL_G_EACH_CLOSED_ROLE_REVIEW_REQUIRED')
        latest=_utc(latest_decision_at);snapshots=[];proofs=[];previous_known=None;first_clock=clocks[required[1]]
        for j,key in enumerate(required,f-1):
            c=clocks[key]
            _need(type(c)is V2SnapshotClockEvidence and c.universe.root.lane=='ACTUAL_REVIEW_ONLY' and c.universe.root.rules_hash==slot.rules_hash and c.db_path==first_clock.db_path and c.registry_scope==first_clock.registry_scope,'ORIGINAL_G_ACTUAL_CLOCK_CUSTODY_OR_RULES')
            known=_utc(c.decision_at);_need(previous_known is None or previous_known<known,'ORIGINAL_G_ACTUAL_REVIEW_CLOCK_REGRESSION')
            deadline=min(latest,_utc(bars.iloc[j+1]['bar_start'])) if j<i else latest
            s=verify_actual_clock(c,frames,snapshot_id=slot.snapshot_id,instrument_id=slot.instrument_id,timeframe=slot.timeframe,market_as_of=idx[j],latest_decision_at=deadline)
            _need(s is not None,'ORIGINAL_G_INDEPENDENT_ACTUAL_SOURCE_OR_REGISTRY_CLOCK_UNVERIFIED')
            previous_known=known;snapshots.append(s);proofs.append((key,s.evidence_reference))
        absent,initial,prior,signal=snapshots[0],snapshots[1],snapshots[-2],snapshots[-1]
        _need(not any(m.stable_id==slot.zone_id for m in absent.universe.members) and not any(x.raw_id==slot.zone_id for x in absent.universe.exclusions),'ORIGINAL_G_PRIOR_RAW_ABSENCE_NOT_PROVED')
        first=_raw_member(initial,slot);_need(idx[f-1]<_utc(first.confirmed_at)<=idx[f]<=_utc(first.known_at)<=_utc(first_clock.decision_at),'ORIGINAL_G_FIRST_ADMISSION_CLOCK_UNPROVED')
        record=_registry_member(initial,first_clock,slot)
        _need(_utc(record['first_known_at'])==_utc(initial.universe.root.registry_known_at),'ORIGINAL_G_REGISTRY_NOT_FIRST_ADMISSION')
        start=build_g_zone_archive(initial,bars,slot.zone_id);origin=start.zone
        for j,s in enumerate(snapshots[1:-1],f):
            c=clocks[idx[j].isoformat()];m=_raw_member(s,slot);row=_registry_member(s,c,slot)
            _need(_member_binding(m)==_member_binding(first) and row==record,'ORIGINAL_G_FIXED_ROLE_VERSION_CONTINUITY_UNPROVED')
            z=next((v for v in s.zones if v.zone_id==slot.zone_id),None)
            _need(z is not None and z.associated_mn_w1 and FrozenZone.from_structure(z,bars,frozen_idx=f,valid=True)==origin,'ORIGINAL_G_FROZEN_PARENT_OR_ZONE_CHANGED')
        _need(prior.evidence_reference==slot.prior_evidence_id and signal.evidence_reference==slot.signal_evidence_id and prior.prefix_digests==dict(slot.prior_prefix_digests) and signal.prefix_digests==dict(slot.signal_prefix_digests) and prior.zone_proof_id(slot.zone_id)==slot.zone_freeze_proof_id,'ORIGINAL_G_SLOT_CATALOG_BINDING_MISMATCH')
        oa=build_g_obstacle_archive(signal,bars);_need(oa.signal_index==i,'ORIGINAL_G_SIGNAL_OBSTACLE_ROOT_MISMATCH')
        a,tick=_source_tick(clocks[required[-1]],slot,frames,idx[i],_utc(clocks[required[-1]].decision_at))
        _need(type(tick)in(int,float) and isfinite(tick) and tick>0 and all(abs(float(v)/tick-round(float(v)/tick))<=1e-7 for v in bars.iloc[:i+1][['open','high','low','close']].to_numpy().ravel()),'ORIGINAL_G_TICK_GRID_UNVERIFIED')
        result=_trigger_component(slot,bars,origin,oa.obstacles,symbol=a['symbol'],tick=tick,synthetic=False)
        # Return the *initial* rather than i-1 zone archive, preserving both
        # historical evidence clocks for the existing native adapter.
        start=replace(start,provenance='archived',archived_at=initial.registry_known_at,clock=first_clock)
        oa=replace(oa,provenance='archived',archived_at=signal.registry_known_at,clock=clocks[required[-1]])
        return {**result,'actual_source_verified':True,'original_clock_bindings':tuple(proofs),'original_registry_first_known_at':str(record['first_known_at']),
                'original_zone_freeze_proof_id':start.proof_id,'current_prior_zone_proof_id':slot.zone_freeze_proof_id,
                'zone_archive':start,'obstacle_archive':oa,'actual_tick_size':tick,'actual_symbol':a['symbol']}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,StopIteration,OSError,sqlite3.Error)as e:
        return _base(str(e) if type(e)is ValueError and str(e).isupper() else 'ORIGINAL_G_ACTUAL_EVIDENCE_UNVERIFIED',synthetic=False)

@dataclass(frozen=True)
class OldFixedVersionReplayInput:
    """Typed original archive inputs, no caller-computed proof accepted."""
    slot:CandidateSlot
    frames:dict
    clocks:dict
    initial_as_of:object
    latest_decision_at:object
    request:object
    current_source_snapshot_id:str
    native_calendar:object|None=None

def _typed_request_binding(slot,frames,request,decision,*,synthetic):
    from .g_adapter import GAdapterInput
    _need(type(request)is GAdapterInput and request.synthetic_fixture is synthetic and request.synthetic_scoped_receipt is None and request.path==slot.rule and _utc(request.cutoff)==_utc(decision),'ORIGINAL_G_NATIVE_REQUEST_SCOPE_OR_LANE')
    f=request.frame
    _need(f is not None and (f.instrument_id,f.snapshot_id,f.timeframe)==(slot.instrument_id,slot.snapshot_id,slot.timeframe) and f.bars.equals(frames[slot.timeframe]),'ORIGINAL_G_NATIVE_REQUEST_FRAME_SCOPE')
    _need(request.zone is not None and request.obstacles is not None and request.obstacles.signal_index==slot.signal_idx and _utc(request.obstacles.as_of)==_utc(slot.cutoff),'ORIGINAL_G_NATIVE_REQUEST_SLOT_ARCHIVE_SCOPE')
    return f

def run_actual_fixed_original_version(inputs):
    """Old-origin exact V2 proof + actual typed original G execution entry.

    No caller flags/receipt can bypass the independent source readback. Quote
    evidence is never inferred from OHLC. Missing costs/quote leave explicit
    technical proof only, not a formal opportunity. Full A inventory and
    original decisions still required of downstream consumer.
    """
    try:
        _need(type(inputs)is OldFixedVersionReplayInput and isinstance(inputs.current_source_snapshot_id,str) and inputs.current_source_snapshot_id,'ORIGINAL_G_TYPED_NATIVE_INPUT_REQUIRED')
        slot,frames,req=inputs.slot,inputs.frames,inputs.request
        f=_typed_request_binding(slot,frames,req,inputs.latest_decision_at,synthetic=False)
        proof=verify_fixed_original_version_replay(slot,frames,inputs.clocks,initial_as_of=inputs.initial_as_of,latest_decision_at=inputs.latest_decision_at)
        if proof['status']!='CURRENT_FIRST_TRIGGER_VERIFIED':return {**proof,'native_execution_result':None}
        _need(proof.get('actual_source_verified')is True,'ORIGINAL_G_NATIVE_OLD_VERSION_NOT_ADMITTED')
        if proof['event'].status in ('MISSED','INVALID'):
            return {**proof,'native_execution_result':None,'native_execution_status':'ORIGINAL_G_FIRST_TRIGGER_ALREADY_TERMINAL'}
        zone,obs=proof['zone_archive'],proof['obstacle_archive'];origin=req.zone.zone
        _need(req.zone.proof_id in (slot.zone_freeze_proof_id,zone.proof_id) and replace(origin,frozen_idx=zone.zone.frozen_idx)==zone.zone and req.obstacles.proof_id==obs.proof_id and req.obstacles.obstacles==obs.obstacles,'ORIGINAL_G_NATIVE_REQUEST_ORIGINAL_ZONE_OR_SIGNAL_OBSTACLE_MISMATCH')
        _need(req.tick_size==proof['actual_tick_size'] and f.symbol==proof['actual_symbol'] and 'source_id'in f.bars and f.bars.source_id.eq(f.source_id).all(),'ORIGINAL_G_NATIVE_SOURCE_TICK_OR_IDENTITY_MISMATCH')
        _need(req.market_as_of is not None and _utc(req.market_as_of)==max(_utc(fr.index[-1]) for fr in frames.values()),'ORIGINAL_G_NATIVE_ACTUAL_CURRENT_CLOCK_SCOPE')
        if req.quote is None or req.quote.quote_archive is None or req.quote.timed_cost is None or req.quote.confirmation_clock is None:
            return {**proof,'native_execution_result':None,'native_execution_status':'ORIGINAL_G_ACTUAL_QUOTE_COST_OR_CONFIRMATION_NOT_ADMITTED'}
        from .formal_v2_kernels import run_g_v2
        # Use genuine old initial clock and exact signal obstacle clock rather
        # than the provisional current-prior archive from an inventory slot.
        bound=replace(req,zone=zone,obstacles=obs,approved_structure_frames=frames)
        sig=inputs.clocks[_utc(slot.cutoff).isoformat()]
        result=run_g_v2(sig.universe,frames,bound,synthetic=False,db_path=sig.db_path,registry_scope=sig.registry_scope,current_source_snapshot_id=inputs.current_source_snapshot_id,native_calendar=inputs.native_calendar)
        return {**proof,'native_execution_result':result,'native_execution_status':result['status'],
                'native_bound_request':bound if result.get('status')=='ACTUAL_KERNEL_RUN' and result.get('source_authority_verified')is True else None}
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,sqlite3.Error,OSError)as e:
        return {**_base(str(e) if type(e)is ValueError and str(e).isupper() else 'ORIGINAL_G_NATIVE_EXECUTION_UNVERIFIED',synthetic=False),'native_execution_result':None}

def rehearse_fixed_original_version_adapter(slot,frames,universe,request,*,original_zone):
    """Synthetic old-origin through original V2 adapter, no actual promotion."""
    try:
        from src.production.structure.formal_obstacle_v2 import Universe,_rows
        from src.production.g import Obstacle
        from .g_adapter import prefix_digest
        from .formal_v2_kernels import run_synthetic_g_v2
        _need(type(universe)is Universe and universe.root.lane=='SYNTHETIC_ONLY','ORIGINAL_G_SYNTHETIC_UNIVERSE_REQUIRED')
        f=_typed_request_binding(slot,frames,request,request.cutoff,synthetic=True);bars=f.bars;idx=pd.DatetimeIndex(bars.index).tz_convert('UTC')
        o=tuple(Obstacle(k,*b,role,stars,kind,True,int(idx.searchsorted(max(_utc(confirmed),_utc(created)),side='left')),True)for k,b,role,stars,kind,confirmed,created in _rows(universe))
        proof=_trigger_component(slot,bars,original_zone,o,symbol=f.symbol,tick=request.tick_size,synthetic=True)
        if proof['status']!='CURRENT_FIRST_TRIGGER_VERIFIED':return {**proof,'native_execution_result':None}
        j=original_zone.frozen_idx;za=replace(request.zone,zone=original_zone,as_of=idx[j],max_input_bar_end=idx[j],archived_at=idx[j],prefix_sha256=prefix_digest(bars,j))
        if request.quote is None or request.quote.quote_archive is None or request.quote.timed_cost is None:
            return {**proof,'native_execution_result':None,'native_execution_status':'ORIGINAL_G_SYNTHETIC_QUOTE_COST_MISSING'}
        bound=replace(request,zone=za,obstacles=replace(request.obstacles,obstacles=o))
        result=run_synthetic_g_v2(universe,frames,bound)
        return {**proof,'native_execution_result':result,'native_execution_status':result['status'], 'native_bound_request':bound if result.get('status')=='SYNTHETIC_KERNEL_RUN' else None}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError)as e:return {**_base(str(e),synthetic=True),'native_execution_result':None}

def _map_native_proved_event(slot,proof,*,asset,frame,synthetic=False):
    """Common original runtime identity, frozen target and active age gate."""
    from .current_event_candidate_v2 import _g_current_plan,_canonical
    from .runner import GCandidate
    native=proof['native_execution_result'];bound=proof.get('native_bound_request')
    _need(proof['status']=='CURRENT_FIRST_TRIGGER_VERIFIED' and native.get('status')==('SYNTHETIC_KERNEL_RUN'if synthetic else 'ACTUAL_KERNEL_RUN')
          and native.get('source_authority_verified')is (not synthetic) and (synthetic or proof.get('actual_source_verified')is True)
          and bound is not None,'ORIGINAL_G_CURRENT_NATIVE_EXECUTION_UNVERIFIED')
    born=proof['event'];last=len(frame)-1
    g,assessment=_g_current_plan(slot,native['kernel_result'],asset,last,synthetic=synthetic)
    # Original first trigger identity and frozen target are retained, not
    # resampled from a later obstacle, synthetic proof or caller summary.
    _need(g.event_id==born.event_id and g.signal_idx==born.signal_idx and
          (g.zone_id,g.zone_version,g.zone_lower,g.zone_upper)==(born.zone_id,born.zone_version,born.zone_lower,born.zone_upper)
          and g.target==born.target and g.target_obstacle==born.target_obstacle and g.target_geometry==born.target_geometry,
          'ORIGINAL_G_CURRENT_NATIVE_BIRTH_TARGET_OR_ID_CHANGED')
    _need(bound.zone.zone.frozen_idx==proof['initial_frozen_index'] and bound.zone.zone.frozen_idx<slot.signal_idx-1
          and bound.obstacles.signal_index==slot.signal_idx,'ORIGINAL_G_CURRENT_NATIVE_WRONG_ORIGIN_BINDING')
    eid=_canonical(slot)
    return {'candidate':GCandidate(eid,bound),'canonical_event_id':eid,'native_event_id':g.event_id,
            'assessment_eligible':assessment['eligible'],'confirmed_age_bars':last-g.confirmation_idx}

def map_actual_fixed_old_g_candidate(slot,prepared,inputs,freshness_evidence,*,frames,asset,cutoff):
    """Narrow old-version alternative to the intentionally unchanged i-1 mapper.

    Returns one in-process GCandidate only after independent original genesis,
    all pre-trigger clocks, exact current freshness and full native original
    active assessment. Never a complete current inventory or formal A flag.
    """
    from .current_event_candidate_v2 import _scope,_fresh,_out
    try:
        c,f=_scope(slot,prepared,asset,frames,cutoff)
        _need(type(inputs)is OldFixedVersionReplayInput and inputs.slot==slot and inputs.request is prepared.request
              and inputs.current_source_snapshot_id==prepared.current_source_snapshot_id
              and inputs.native_calendar==prepared.native_calendar and _utc(inputs.latest_decision_at)==c
              and set(inputs.frames)==set(frames) and all(v.equals(inputs.frames[k])for k,v in frames.items()),
              'ORIGINAL_G_CURRENT_TYPED_INPUT_SCOPE_MISMATCH')
        signal=inputs.clocks.get(_utc(slot.cutoff).isoformat())
        _need(type(signal)is V2SnapshotClockEvidence and signal.universe==prepared.universe
              and signal.db_path==prepared.db_path and signal.registry_scope==prepared.registry_scope,
              'ORIGINAL_G_CURRENT_NATIVE_SIGNAL_SOURCE_MISMATCH')
        _fresh(prepared,frames,slot,c,freshness_evidence)
        proof=run_actual_fixed_original_version(inputs)
        _need(proof.get('native_execution_status')=='ACTUAL_KERNEL_RUN',
              proof.get('reason','ORIGINAL_G_CURRENT_NATIVE_EXECUTION_UNVERIFIED')if proof.get('status')!='CURRENT_FIRST_TRIGGER_VERIFIED'else 'ORIGINAL_G_CURRENT_NATIVE_EXECUTION_UNVERIFIED')
        mapped=_map_native_proved_event(slot,proof,asset=asset,frame=f)
        return _out('CURRENT_EVENT_BINDING_ONLY_NOT_INVENTORY',status='ACTUAL_CURRENT_G_CANDIDATE_MAPPED',
                    actual_current_event_verified=True,**mapped)
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,ArithmeticError,OSError,sqlite3.Error)as e:
        return _out(str(e)if type(e)is ValueError and str(e).isascii()and str(e).replace('_','').isalnum()else 'ORIGINAL_G_CURRENT_EVENT_CONTRACT_REJECTED')
