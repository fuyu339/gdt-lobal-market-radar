"""Actual typed GB phase projection; no issuance of clocks, quote or A proof."""
import pandas as pd
import sqlite3,json
from contextlib import closing
from math import isfinite
from src.production.structure.formal_obstacle_v2 import PERIODS,_rows
from src.production.integration.historical_inventory import CandidateSlot,_digest
from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence,verify_actual_clock
from src.production.integration.gb_lifecycle_phase_v2 import replay_phase_v2,RETEST_TTL,CONFIRMED_TTL
from src.production.g import FrozenZone,Obstacle,replay_g

def _utc(x):
    t=pd.Timestamp(x)
    if pd.isna(t) or t.tz is None:raise ValueError('CLOCK_NOT_AWARE')
    return t.tz_convert('UTC')

def _blocked(reason):
    return {'schema':'GDT_GB_ACTUAL_PHASE_V2','status':'UNKNOWN','reason':reason,'M5':'LOCKED',
            'actual_clock_binding_verified':False,'formal_trade_eligible':None,'formal_exhaustive':False,
            'live_inventory_ready':False,'actual_fill':None,'phase_projection':None}

def _source_tick(clock,slot,frames,market,deadline):
    # The historical OHLC hash omits tick_size. Re-read the exact admitted B
    # source, not a configured guess or a tick supplied by the caller.
    from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest,_approved_current_source,_safe_db_path
    from src.production.integration.native_catalog_registry import _tick_component
    from types import SimpleNamespace
    source_snapshot=clock.source_snapshot_id or slot.snapshot_id
    q=ActualAttentionRequest(clock.db_path,source_snapshot,slot.instrument_id,slot.timeframe,market,deadline)
    admitted,_,_=_approved_current_source(q,market,deadline,lambda *a,**k:None,native_calendar=clock.native_calendar)
    path=_safe_db_path(clock.db_path,create=False)
    if path is None:raise ValueError('ACTUAL_GB_TICK_SOURCE_UNAVAILABLE')
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        row=db.execute("SELECT manifest_json FROM snapshots WHERE snapshot_id=?",(source_snapshot,)).fetchone()
    manifest=json.loads(row[0])
    asset=next(a for a in manifest['assets'] if a['instrument_id']==slot.instrument_id)
    evidence=_tick_component(admitted,SimpleNamespace(timeframe=slot.timeframe,as_of=market),asset)
    if evidence.get('status')!='EXPLICIT_APPROVED_PREFIX_TICK_CAPTURED':raise ValueError('ACTUAL_GB_SOURCE_TICK_UNVERIFIED')
    return asset,evidence['tick_size']

def _new_original_version(slot,member,prior_decision):
    """Same conservative first-admission condition as original G-R.

    A long-lived version may already have a breakout, conversion, expiry or
    unresolved event. No new B may be inferred from freezing it again. No
    independent older lifecycle seed transport is implemented here.
    """
    try:
        return (member.stable_id==slot.zone_id and type(member.version)is int
                and type(slot.zone_version)is int and member.version==slot.zone_version==1
                and member.active is True and member.conversion is None
                and member.role==('resistance' if slot.rule=='G3' else 'support')
                and _utc(slot.prior_as_of)<=_utc(member.known_at)<=_utc(prior_decision))
    except (ValueError,TypeError,AttributeError):return False

def project_actual_gb(slot,frames,clocks,*,latest_decision_at):
    """All clocks are separately pinned ACTUAL V2 reviews, not booleans.

    Exact demand is prior root, B root and every following completed root
    through the provided end (bounded by the two original six-bar periods).
    Independently verify source, period calendar, chronology, all role/method
    reviews and versions at each root. Later revisions to earlier bars must
    match each earlier prefix digest or the projection remains UNKNOWN.
    """
    try:
        if type(slot)is not CandidateSlot or slot.method!='G' or slot.rule not in ('G3','G4') or slot.direction!=('long' if slot.rule=='G3' else 'short'):
            return _blocked('ACTUAL_GB_TYPED_SLOT_REQUIRED')
        if set(frames)!=set(PERIODS):return _blocked('ACTUAL_COMPLETE_PERIOD_FRAMES_REQUIRED')
        bars=frames[slot.timeframe];idx=pd.DatetimeIndex(bars.index)
        i=slot.signal_idx
        if (type(i)is not int or slot.pattern_start_idx!=i or not 1<=i<len(idx) or idx.tz is None
            or not idx.is_unique or not idx.is_monotonic_increasing or 'bar_start' not in bars
            or 'is_closed' not in bars or not bars['is_closed'].eq(True).all()
            or _utc(slot.cutoff)!=idx[i] or _utc(slot.prior_as_of)!=idx[i-1]):
            return _blocked('ACTUAL_GB_SLOT_CALENDAR_CLOCK_MISMATCH')
        payload=['G',slot.instrument_id,slot.snapshot_id,slot.timeframe,slot.cutoff,slot.rules_hash,
                 slot.direction,slot.rule,slot.prior_as_of,slot.zone_id,slot.zone_version]
        if _digest(payload)!=slot.slot_id:return _blocked('ACTUAL_GB_SLOT_ID_MISMATCH')
        latest=_utc(latest_decision_at)
        end=min(len(idx)-1,i+RETEST_TTL+CONFIRMED_TTL)
        required=tuple(t.isoformat() for t in idx[i-1:end+1])
        if set(clocks)!=set(required):return _blocked('ACTUAL_EACH_CLOSED_ROOT_TYPED_CLOCK_REQUIRED')
        # No unverified later bars are supplied to the technical replay.
        bars=bars.iloc[:end+1]
        snapshots=[];proven=[];previous_known=None
        for j,key in enumerate(required,i-1):
            c=clocks[key]
            if type(c)is not V2SnapshotClockEvidence or c.universe.root.lane!='ACTUAL_REVIEW_ONLY':
                return _blocked('ACTUAL_GB_TYPED_REVIEW_REQUIRED')
            r=c.universe.root
            if r.rules_hash!=slot.rules_hash:return _blocked('ACTUAL_GB_RULES_CHANGED')
            # Before next possible touch/event bar, or actual latest cutoff.
            deadline=min(latest,_utc(frames[slot.timeframe].iloc[j+1]['bar_start'])) if j+1<len(idx) else latest
            if previous_known is not None and _utc(c.decision_at)<previous_known:return _blocked('ACTUAL_GB_CLOCK_REGRESSION')
            if snapshots:
                prior=clocks[required[0]]
                if c.db_path!=prior.db_path or c.registry_scope!=prior.registry_scope:
                    return _blocked('ACTUAL_GB_SOURCE_CUSTODY_CHANGED')
            snapshot=verify_actual_clock(c,frames,snapshot_id=slot.snapshot_id,instrument_id=slot.instrument_id,
                    timeframe=slot.timeframe,market_as_of=idx[j],latest_decision_at=deadline)
            if snapshot is None:return _blocked('ACTUAL_GB_ROOT_SOURCE_CALENDAR_OR_CLOCK_UNVERIFIED')
            previous_known=_utc(c.decision_at)
            snapshots.append(snapshot)
            proven.append({'bar_end':key,'actual_decision_at':previous_known.isoformat(),'review_sha256':snapshot.evidence_reference})
        origin,signal=snapshots[:2]
        if (origin.evidence_reference!=slot.prior_evidence_id or signal.evidence_reference!=slot.signal_evidence_id
            or origin.prefix_digests!=dict(slot.prior_prefix_digests) or signal.prefix_digests!=dict(slot.signal_prefix_digests)):
            return _blocked('ACTUAL_GB_SLOT_ORIGIN_SIGNAL_PROOF_MISMATCH')
        z=next((z for z in origin.zones if z.zone_id==slot.zone_id and z.zone_version==slot.zone_version),None)
        if z is None or origin.zone_proof_id(z.zone_id)!=slot.zone_freeze_proof_id or not z.associated_mn_w1:
            return _blocked('ACTUAL_GB_ORIGINAL_ZONE_VERSION_OR_PARENT_UNVERIFIED')
        member=next((m for m in origin.universe.members if m.stable_id==slot.zone_id),None)
        if not _new_original_version(slot,member,clocks[required[0]].decision_at):
            return _blocked('ACTUAL_GB_ORIGINAL_LIFECYCLE_SEED_UNPROVED')
        frozen=FrozenZone.from_structure(z,bars,frozen_idx=i-1,valid=True)
        obs=[]
        for k,b,role,stars,kind,confirmed,created in _rows(signal.universe):
            available=int(idx.searchsorted(max(_utc(confirmed),_utc(created)),side='left'))
            if available>i:return _blocked('ACTUAL_GB_OBSTACLE_AFTER_B')
            obs.append(Obstacle(k,*b,role,stars,kind,True,available,True))
        asset,tick=_source_tick(clocks[required[1]],slot,frames,idx[i],_utc(clocks[required[1]].decision_at))
        if type(tick) not in (int,float) or not isfinite(tick) or tick<=0:return _blocked('ACTUAL_GB_CONFIGURED_TICK_UNVERIFIED')
        if any(abs(float(v)/tick-round(float(v)/tick))>1e-7 for v in bars[['open','high','low','close']].to_numpy().ravel()):
            return _blocked('ACTUAL_GB_TICK_GRID_UNVERIFIED')
        # A no-birth result is scoped to this exact first-admission B close.
        # Never use later rows to classify a prior slot, or infer a negative
        # from absent quotes/unknown ATR/zone/lifecycle. All typed source,
        # calendar, quality, original member, tick and obstacle gates above
        # are mandatory even for this narrow technical negative.
        if len(idx)==i+1:
            at_b=replay_g(bars,frozen,tuple(obs),instrument=asset['symbol'],timeframe=slot.timeframe,
                    tick_size=tick,obstacles_complete=True,history_complete=True)[slot.rule]
            if (at_b.status=='WATCH' and at_b.signal_idx is None and at_b.breakout_idx is None
                and at_b.confirmation_idx is None and not at_b.flags and at_b.last_status_idx==i
                and all(at_b.gates.get(k) is True for k in ('history','timeframe','zone','active'))
                and at_b.transitions[-1]['reason']=='AWAIT_FIRST_TOUCH_OR_CLOSED_BREAKOUT'):
                return {**_blocked('ORIGINAL_FIRST_ADMISSION_B_CLOSE_NO_BREAKOUT'),
                        'status':'NO_BIRTH_TECHNICALLY_VERIFIED','actual_clock_binding_verified':True,
                        'slot_id':slot.slot_id,'root_clock_bindings':proven,'technical_no_birth':True,
                        'formal_slot_exhaustive':False}
        result=replay_phase_v2(bars,frozen,tuple(obs),instrument_id=slot.instrument_id,instrument=asset['symbol'],
                    timeframe=slot.timeframe,tick_size=tick,path=slot.rule,expected_bar_ends=bars.index,obstacles_complete=True)
        if result.get('breakout_index')!=i or not result.get('phase_clock_verified'):
            return _blocked('ACTUAL_GB_ORIGINAL_B_OR_PHASE_PROJECTION_UNVERIFIED')
        return {**_blocked('ACTUAL_TECHNICAL_PHASE_ONLY_NO_QUOTE_OR_TRANSACTION'), 'status':'ACTUAL_TECHNICAL_PHASE',
            'actual_clock_binding_verified':True,'slot_id':slot.slot_id,'root_clock_bindings':proven,
            'phase_projection':result}
    except (TypeError,ValueError,KeyError,IndexError,AttributeError,StopIteration,OverflowError,OSError,sqlite3.Error):
        return _blocked('ACTUAL_GB_MALFORMED_OR_UNVERIFIED_INPUT')
