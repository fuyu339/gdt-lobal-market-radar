"""Narrow original G-R technical birth/first-transition V2 adapter.

Actual execution quotes necessarily follow signal/confirmation; never insert
later quotes at birth. This bridge cannot certify the full current inventory.
"""
from dataclasses import asdict
from math import isfinite
import sqlite3
import pandas as pd
from src.production.integration.historical_inventory import CandidateSlot,_digest,_iso
from src.production.g import FrozenZone,Obstacle,GEvent,replay_g
from src.production.lifecycle import DEFAULT_TTL,make_event,advance_event

def _need(ok,reason):
    if not ok:raise ValueError(reason)

def _blocked(reason,synthetic):
    return {'status':'UNKNOWN','reason':reason,'lane':'SYNTHETIC_ONLY' if synthetic else 'ACTUAL_HISTORICAL_TECHNICAL_ONLY',
            'M5':'LOCKED','formal_trade_eligible':None,'formal_net_RR':None,'actual_fill':None,
            'actual_source_verified':False,'historical_exhaustive':False,'live_inventory_ready':False,'event':None}

def _slot_scope(slot,bars,zone):
    _need(type(slot)is CandidateSlot and slot.method=='G' and slot.rule in ('G1','G2')
          and slot.direction==('long' if slot.rule=='G1' else 'short'),'G_REVERSE_SLOT_SCOPE_REQUIRED')
    i=slot.signal_idx
    _need(type(i)is int and i>=30 and i<len(bars) and slot.pattern_start_idx==i and zone.frozen_idx==i-1,
          'G_REVERSE_SLOT_SIGNAL_OR_FREEZE_INDEX_INVALID')
    _need(isinstance(bars.index,pd.DatetimeIndex) and bars.index.tz is not None and bars.index.is_unique
          and bars.index.is_monotonic_increasing and _iso(bars.index[i])==slot.cutoff and _iso(bars.index[i-1])==slot.prior_as_of,
          'G_REVERSE_SLOT_ACTUAL_CLOSE_MISMATCH')
    _need((zone.zone_id,zone.version,zone.role)==(slot.zone_id,slot.zone_version,'support' if slot.rule=='G1' else 'resistance'),
          'G_REVERSE_SLOT_FROZEN_ZONE_MISMATCH')
    payload=[slot.method,slot.instrument_id,slot.snapshot_id,slot.timeframe,slot.cutoff,slot.rules_hash,slot.direction,
             slot.rule,slot.prior_as_of,slot.zone_id,slot.zone_version]
    _need(slot.slot_id==_digest(payload),'G_REVERSE_SLOT_ID_MISMATCH')

def _technical_birth(slot,bars,zone,obstacles,symbol,tick_size,*,synthetic):
    _slot_scope(slot,bars,zone)
    _need(type(tick_size) in (float,int) and isfinite(tick_size) and tick_size>0,'G_REVERSE_TICK_UNVERIFIED')
    _need(type(zone)is FrozenZone and all(type(o)is Obstacle and o.evidence_verified is True and o.available_idx<=slot.signal_idx for o in obstacles),
          'G_REVERSE_OBSTACLE_ARCHIVE_UNVERIFIED')
    g=replay_g(bars.iloc[:slot.signal_idx+1],zone,obstacles,instrument=symbol,timeframe=slot.timeframe,tick_size=tick_size,
               history_complete=True,obstacles_complete=True)[slot.rule]
    _need(type(g)is GEvent and (g.path,g.direction,g.zone_id,g.zone_version)==(slot.rule,slot.direction,slot.zone_id,slot.zone_version),
          'G_REVERSE_TECHNICAL_ADAPTER_IDENTITY_MISMATCH')
    base={**_blocked('G_REVERSE_BIRTH_SCOPE_ONLY_NO_FULL_INVENTORY',synthetic),
          'actual_source_verified':not synthetic,'slot_id':slot.slot_id,'technical_adapter_status':g.status,
          'technical_adapter_sha256':_digest(asdict(g))}
    if ((g.signal_idx is None and g.status in ('WATCH','EXPIRED') and all(g.gates.get(k)is True for k in ('history','timeframe','zone')))
        or (g.signal_idx==slot.signal_idx and g.status=='INVALID' and g.gates.get('trigger') is False
            and all(g.gates.get(k)is True for k in ('history','timeframe','zone')))):
        return {**base,'status':'NO_BIRTH_TECHNICALLY_VERIFIED','reason':'G_REVERSE_FROZEN_TRIGGER_ABSENT_OR_FAILED'}
    _need(g.signal_idx==slot.signal_idx and g.confirmation_idx is None and g.status=='WAIT_CONFIRM'
          and all(g.gates.get(k)is True for k in ('history','timeframe','zone','trigger','target')),
          'G_REVERSE_SIGNAL_OR_COMPLETE_FROZEN_PROTECTION_UNVERIFIED')
    identity=f'{symbol}|{slot.timeframe}|{slot.zone_id}|{slot.rule}|{slot.direction}|{g.signal_time}'
    _need(g.event_id==identity and _iso(g.signal_time)==slot.cutoff and g.target_obstacle and g.target_geometry,
          'G_REVERSE_CANONICAL_RUNTIME_EVENT_MISMATCH')
    _need(type(g.stop) in (int,float) and type(g.target) in (int,float)
          and isfinite(g.stop) and isfinite(g.target) and min(g.stop,g.target)>0
          and (g.stop<g.target if slot.direction=='long' else g.target<g.stop),'G_REVERSE_FROZEN_BOUNDARIES_INVALID')
    frozen={'entry':None,'entry_style':None,'stop':g.stop,'target':g.target,
            'zone_version':zone.version,'zone_lower':zone.lower,'zone_upper':zone.upper,
            'target_obstacle':g.target_obstacle,'target_geometry':g.target_geometry,
            'runtime_event_id':g.event_id,'signal_idx':g.signal_idx,'slot_id':slot.slot_id}
    event=make_event(instrument=slot.instrument_id,timeframe=slot.timeframe,zone_id=slot.zone_id,
          strategy=slot.rule,direction=slot.direction,signal_time=slot.cutoff,frozen=frozen,
          ttl=DEFAULT_TTL['GR_WAIT_CONFIRM'],status='WAIT_CONFIRM')
    return {**base,'status':'TECHNICAL_BIRTH_DERIVED','event':event,'canonical_event_id':event['event_id'],
            'runtime_event_id':g.event_id,'birth_binding_sha256':_digest(event)}

def _confirmation_transitions(slot,bars,zone,obstacles,symbol,tick_size,*,synthetic):
    """Replay each original G-R confirmation-wait close, through max 3 bars.

    Confirmation closes the technical waiting phase; six confirmed bars are
    a separate quote/entry lifecycle and are not advanced here.
    """
    birth=_technical_birth(slot,bars,zone,obstacles,symbol,tick_size,synthetic=synthetic)
    _need(birth['status']=='TECHNICAL_BIRTH_DERIVED','G_REVERSE_TECHNICAL_BIRTH_NOT_AVAILABLE')
    i=slot.signal_idx;count=len(bars)-1-i
    _need(1<=count<=DEFAULT_TTL['GR_WAIT_CONFIRM'],'G_REVERSE_WAIT_PREFIX_EXCEEDS_ORIGINAL_CONFIRMATION_WINDOW')
    current=birth['event'];receipts=[]
    for j in range(i+1,len(bars)):
        # A technical proof exists at each cutoff; never let future cutoff
        # information choose a confirmation or resolve an earlier ambiguity.
        g=replay_g(bars.iloc[:j+1],zone,obstacles,instrument=symbol,timeframe=slot.timeframe,tick_size=tick_size,
                   history_complete=True,obstacles_complete=True)[slot.rule]
        _need((g.signal_idx,g.event_id,g.stop,g.target)==(i,birth['runtime_event_id'],
              birth['event']['frozen']['stop'],birth['event']['frozen']['target']),'G_REVERSE_FROZEN_PLAN_CHANGED')
        _need('PATH_UNKNOWN' not in g.flags,'G_REVERSE_AMBIGUOUS_BOUNDARY_PATH')
        if g.confirmation_idx==j:
            expected='CONFIRMED';flags={'strategy_confirmation_verified':True}
        elif g.confirmation_idx is None and g.status in ('WAIT_CONFIRM','INVALID','MISSED','EXPIRED'):
            expected=g.status;flags={'invalidated':True} if g.status=='INVALID' else {}
        else:raise ValueError('G_REVERSE_TRANSITION_STATE_UNSUPPORTED')
        bar={k:float(bars.iloc[j][k]) for k in ('open','high','low','close')}
        bar.update(bar_end=_iso(bars.index[j]),is_closed=True,**flags)
        advanced=advance_event(current,[bar])
        _need(advanced['status']==expected,'G_REVERSE_ORIGINAL_LIFECYCLE_DISAGREES_WITH_FROZEN_KERNEL')
        if expected=='CONFIRMED':_need(advanced['confirmed_age']==0,'G_REVERSE_CONFIRMED_SIX_BAR_CLOCK_STARTED_TOO_EARLY')
        receipts.append({'event':advanced,'technical_adapter_status':g.status,'transition_at':bar['bar_end'],
              'verified_flags':flags,'transition_binding_sha256':_digest({'birth':birth['birth_binding_sha256'],'previous_event':current,'event':advanced,'bar':bar})})
        current=advanced
        if expected!='WAIT_CONFIRM':break
    last=receipts[-1]
    return {**birth,**last,'status':'TECHNICAL_FIRST_TRANSITION_VERIFIED' if count==1 else 'TECHNICAL_CONFIRMATION_WAIT_REPLAYED',
            'reason':'G_REVERSE_CONFIRMATION_WAIT_ONLY_NO_QUOTE_OR_FULL_INVENTORY',
            'transition_receipts':receipts,'unprocessed_closed_bars':count-len(receipts)}

def _first_transition(slot,bars,zone,obstacles,symbol,tick_size,*,synthetic):
    _need(len(bars)==slot.signal_idx+2,'G_REVERSE_FIRST_TRANSITION_EXACT_NEXT_PREFIX_REQUIRED')
    return _confirmation_transitions(slot,bars,zone,obstacles,symbol,tick_size,synthetic=synthetic)

def rehearse_g_reversal(slot,bars,zone,obstacles,*,symbol,tick_size,first_transition=False,confirmation_wait=False):
    """Isolated fixture, no actual authority."""
    try:
        _need(not(first_transition and confirmation_wait),'G_REVERSE_TRANSITION_MODE_CONFLICT')
        fn=_confirmation_transitions if confirmation_wait else _first_transition if first_transition else _technical_birth
        return fn(slot,bars,zone,obstacles,symbol,tick_size,synthetic=True)
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError) as ex:return _blocked(str(ex),True)

def _require_new_prior_version(slot,m,prior_decision):
    """Older/revised raw versions need earlier lifecycle proof; no refreeze."""
    prior=pd.Timestamp(slot.prior_as_of);known=pd.Timestamp(m.known_at);decision=pd.Timestamp(prior_decision)
    _need(m.stable_id==slot.zone_id and m.version==slot.zone_version==1 and m.conversion is None
          and known.tz is not None and prior.tz is not None and decision.tz is not None
          and prior<=known<=decision,'G_ORIGINAL_PRIOR_ZONE_LIFECYCLE_SEED_UNPROVED')

def derive_actual_g_reversal(slot,frames,prior_clock,signal_clock,*,next_clock=None,transition_clocks=()):
    """Re-read actual V2 prior/signal/optional next clocks; no detached result."""
    from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence,verify_actual_clock
    from src.production.structure.formal_replay import build_g_zone_archive,build_g_obstacle_archive
    from src.production.data.pipeline import load_config
    try:
        _need(type(slot)is CandidateSlot and slot.method=='G' and slot.rule in ('G1','G2'),'G_REVERSE_SLOT_SCOPE_REQUIRED')
        _need(type(prior_clock)is V2SnapshotClockEvidence and type(signal_clock)is V2SnapshotClockEvidence,'G_REVERSE_ACTUAL_CLOCKS_REQUIRED')
        bars=frames[slot.timeframe];i=slot.signal_idx
        _need(type(i)is int and i>=30 and i<len(bars) and 'bar_start' in bars,'G_REVERSE_ACTUAL_EXECUTION_FRAME_REQUIRED')
        opts={'snapshot_id':slot.snapshot_id,'instrument_id':slot.instrument_id,'timeframe':slot.timeframe}
        p=verify_actual_clock(prior_clock,frames,**opts,market_as_of=slot.prior_as_of,latest_decision_at=bars.iloc[i]['bar_start'])
        s=verify_actual_clock(signal_clock,frames,**opts,market_as_of=slot.cutoff,latest_decision_at=signal_clock.decision_at)
        _need(p is not None and s is not None and p.universe.root.rules_hash==s.universe.root.rules_hash==slot.rules_hash,
              'G_REVERSE_ACTUAL_PRIOR_OR_SIGNAL_CLOCK_UNVERIFIED')
        _need(p.evidence_reference==slot.prior_evidence_id and s.evidence_reference==slot.signal_evidence_id
              and p.prefix_digests==dict(slot.prior_prefix_digests) and s.prefix_digests==dict(slot.signal_prefix_digests),
              'G_REVERSE_ACTUAL_SLOT_CATALOG_PROOF_MISMATCH')
        member=next((m for m in p.universe.members if m.stable_id==slot.zone_id),None)
        _need(member is not None,'G_ORIGINAL_PRIOR_ZONE_MEMBER_MISSING')
        _require_new_prior_version(slot,member,prior_clock.decision_at)
        prior=build_g_zone_archive(p,bars,slot.zone_id);obs=build_g_obstacle_archive(s,bars)
        _need(prior.proof_id==slot.zone_freeze_proof_id and obs.signal_index==i,'G_REVERSE_ACTUAL_ZONE_OR_OBSTACLE_ARCHIVE_MISMATCH')
        assets=[a for a in load_config()[0]['instruments'] if a['instrument_id']==slot.instrument_id]
        _need(len(assets)==1 and slot.timeframe in assets[0].get('required_execution',()),'G_REVERSE_CANONICAL_ASSET_SCOPE')
        a=assets[0];symbol=a['symbol'];tick=a['tick_size']
        _need(type(transition_clocks)is tuple and not(next_clock is not None and transition_clocks),'G_REVERSE_ACTUAL_TRANSITION_CLOCK_MODE_CONFLICT')
        clocks=(next_clock,) if next_clock is not None else transition_clocks
        if not clocks:return _technical_birth(slot,bars,prior.zone,obs.obstacles,symbol,tick,synthetic=False)
        _need(len(clocks)<=DEFAULT_TTL['GR_WAIT_CONFIRM'] and i+len(clocks)<len(bars),'G_REVERSE_ACTUAL_TRANSITION_CLOCK_SCOPE')
        for k,clock in enumerate(clocks,1):
            j=i+k
            _need(type(clock)is V2SnapshotClockEvidence,'G_REVERSE_NEXT_ACTUAL_CLOCK_REQUIRED')
            ceiling=bars.iloc[j+1]['bar_start'] if k<len(clocks) else clock.decision_at
            ns=verify_actual_clock(clock,frames,**opts,market_as_of=bars.index[j],latest_decision_at=ceiling)
            _need(ns is not None and ns.universe.root.rules_hash==slot.rules_hash,'G_REVERSE_NEXT_ACTUAL_CLOCK_UNVERIFIED')
        return _confirmation_transitions(slot,bars.iloc[:i+len(clocks)+1],prior.zone,obs.obstacles,symbol,tick,synthetic=False)
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError,OSError,sqlite3.Error) as ex:return _blocked(str(ex),False)

def _match_original_replay(slot,birth,step,later=None,next_step=None):
    """Compare original recovery fields, not a standalone complete replay."""
    from src.production.lifecycle.recovery import frozen_birth_binding
    _need(isinstance(step,dict) and (step.get('instrument_id'),step.get('timeframe'),_iso(step.get('as_of')),step.get('rules_hash'))==
          (slot.instrument_id,slot.timeframe,slot.cutoff,slot.rules_hash),'G_REVERSE_ORIGINAL_REPLAY_SLOT_SCOPE_MISMATCH')
    _need(isinstance(step.get('births'),list),'G_REVERSE_ORIGINAL_REPLAY_BIRTHS_REQUIRED')
    matched=[]
    for item in step['births']:
        _need(isinstance(item,dict) and isinstance(item.get('event'),dict),'G_REVERSE_ORIGINAL_REPLAY_BIRTH_INVALID')
        e=item['event']
        if (e.get('zone_id'),e.get('strategy'),e.get('direction'),_iso(e.get('signal_time')))==(slot.zone_id,slot.rule,slot.direction,slot.cutoff):
            matched.append(item)
    if birth['status']=='NO_BIRTH_TECHNICALLY_VERIFIED':
        _need(not matched,'G_REVERSE_REPLAY_BIRTH_CONTRADICTS_NEGATIVE_SLOT')
        return {**birth,'slot_replay_binding_verified':True,'replay_mapping_status':'NO_ORIGINAL_BIRTH_EXPECTED'}
    _need(birth['status']=='TECHNICAL_BIRTH_DERIVED' and len(matched)==1,'G_REVERSE_ORIGINAL_REPLAY_BIRTH_MISSING_OR_DUPLICATE')
    rec=matched[0];event=birth['event'];method=(step.get('strategy_evaluations') or {}).get('G') or {}
    _need(rec['event']==event and rec.get('frozen_birth_binding_sha256')==frozen_birth_binding(rec,step)
          and event['event_id'] in method.get('expected_birth_event_ids',[]) and rec.get('strategy_evidence_id')==method.get('evidence_id')
          and rec.get('frozen_evidence_verified') is True,'G_REVERSE_ORIGINAL_REPLAY_BIRTH_PAYLOAD_MISMATCH')
    _need(_iso(rec.get('event_snapshot_as_of'))==slot.cutoff and _iso(rec.get('frozen_snapshot_as_of'))==slot.prior_as_of
          and _iso(rec.get('zone_frozen_at'))==slot.prior_as_of and _iso(rec.get('target_evidence_as_of'))==slot.cutoff
          and rec.get('frozen_evidence_id')==slot.prior_evidence_id and rec.get('frozen_snapshot_id')==slot.snapshot_id
          and slot.prior_prefix_digests.get(slot.timeframe) is not None
          and rec.get('frozen_prefix_sha256')==slot.prior_prefix_digests.get(slot.timeframe),
          'G_REVERSE_ORIGINAL_REPLAY_CAUSAL_FREEZE_MISMATCH')
    out={**birth,'slot_replay_binding_verified':True,'replay_mapping_status':'EXACT_ORIGINAL_BIRTH_BOUND',
         'original_frozen_birth_binding_sha256':rec['frozen_birth_binding_sha256']}
    if later is None:return out
    _need(later['status'] in ('TECHNICAL_FIRST_TRANSITION_VERIFIED','TECHNICAL_CONFIRMATION_WAIT_REPLAYED'),
          'G_REVERSE_ORIGINAL_REPLAY_TRANSITION_SCOPE_MISMATCH')
    steps=next_step if type(next_step)is tuple else (next_step,)
    receipts=later['transition_receipts']
    _need(len(steps)==len(receipts) and later.get('unprocessed_closed_bars')==0,
          'G_REVERSE_ORIGINAL_REPLAY_TRANSITION_COUNT_MISMATCH')
    matched_transitions=[]
    for derived,step2 in zip(receipts,steps):
        _need(isinstance(step2,dict)
          and (step2.get('instrument_id'),step2.get('timeframe'),_iso(step2.get('as_of')),step2.get('rules_hash'))==
              (slot.instrument_id,slot.timeframe,derived['transition_at'],slot.rules_hash),
          'G_REVERSE_ORIGINAL_REPLAY_TRANSITION_SCOPE_MISMATCH')
        matches=[v for v in step2.get('active_event_transitions',()) if isinstance(v,dict) and v.get('event_id')==event['event_id']]
        _need(len(matches)==1,'G_REVERSE_ORIGINAL_REPLAY_TRANSITION_MISSING_OR_DUPLICATE')
        tr=matches[0]
        _need(tr.get('version')==event['version'] and tr.get('verified')is True
              and _iso(tr.get('as_of'))==derived['transition_at'] and tr.get('snapshot_id')==step2.get('snapshot_id')
              and tr.get('frozen_birth_binding_sha256')==rec['frozen_birth_binding_sha256']
              and tr.get('verified_flags')==derived['verified_flags'],
              'G_REVERSE_ORIGINAL_REPLAY_TRANSITION_PAYLOAD_MISMATCH')
        matched_transitions.append(_digest(tr))
    return {**out,'replay_mapping_status':'EXACT_ORIGINAL_BIRTH_AND_FIRST_TRANSITION_BOUND' if len(receipts)==1 else 'EXACT_ORIGINAL_BIRTH_AND_CONFIRMATION_WAIT_BOUND',
            'first_transition':later,'original_transition_binding_sha256':matched_transitions[0],
            'original_transition_binding_sha256s':matched_transitions}

def audit_actual_gr_replay_mapping(slot,frames,prior_clock,signal_clock,*,step,next_clock=None,next_step=None,transition_clocks=(),transition_steps=()):
    try:
        _need((next_clock is None)==(next_step is None) and type(transition_clocks)is tuple and type(transition_steps)is tuple
              and len(transition_clocks)==len(transition_steps) and not(next_clock is not None and transition_clocks),
              'G_REVERSE_ORIGINAL_REPLAY_TRANSITION_PAIR_REQUIRED')
        birth=derive_actual_g_reversal(slot,frames,prior_clock,signal_clock)
        later=derive_actual_g_reversal(slot,frames,prior_clock,signal_clock,next_clock=next_clock,transition_clocks=transition_clocks) if next_clock is not None or transition_clocks else None
        return _match_original_replay(slot,birth,step,later,transition_steps if transition_steps else next_step)
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError) as ex:return _blocked(str(ex),False)

def rehearse_gr_replay_mapping(slot,bars,zone,obstacles,*,symbol,tick_size,step,next_step=None,transition_steps=()):
    try:
        birth=rehearse_g_reversal(slot,bars,zone,obstacles,symbol=symbol,tick_size=tick_size)
        _need(type(transition_steps)is tuple and not(next_step is not None and transition_steps),'G_REVERSE_ORIGINAL_REPLAY_TRANSITION_MODE_CONFLICT')
        later=rehearse_g_reversal(slot,bars,zone,obstacles,symbol=symbol,tick_size=tick_size,
            first_transition=next_step is not None,confirmation_wait=bool(transition_steps)) if next_step is not None or transition_steps else None
        return _match_original_replay(slot,birth,step,later,transition_steps if transition_steps else next_step)
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError) as ex:return _blocked(str(ex),True)

def _clean_typed_confirmed_step(current,slot,request,confirmation_idx,n,*,synthetic,allow_verified_terminal=False):
    """Actual adapter is executed in process on the same closed prefix.

    Deliberately supports only clean surviving technical paths, or the
    original sixth-close expiry. Any boundary/sequence conflict is UNKNOWN.
    """
    from src.production.integration.g_adapter import run_g_adapter,GAdapterInput,decision_plan_from_g_event
    from src.production.integration.automatic_strategy import _quote_prefix,_bar_known_at,_pa_live_quote_suffix
    from src.production.integration.formal_rr_join import verify_join_for_plan
    from src.production.lifecycle.live_quote_path import review_live_quote_path
    _need(type(request)is GAdapterInput and request.synthetic_fixture is synthetic and request.path==slot.rule
          and request.frame.instrument_id==slot.instrument_id and request.frame.snapshot_id==slot.snapshot_id
          and request.frame.timeframe==slot.timeframe,'G_REVERSE_CONFIRMED_TYPED_REQUEST_SCOPE_MISMATCH')
    bars=request.frame.bars;j=confirmation_idx+n;q=request.quote
    _need(n in range(1,7) and len(bars)==j+1 and q is not None and q.quote_archive is not None
          and q.timed_cost is not None,'G_REVERSE_CONFIRMED_EXACT_CLOSED_BAR_OR_TYPED_QUOTE_MISSING')
    _need(current['status']==('CONFIRMED' if n==1 else 'ELIGIBLE') and current['confirmed_age']==n-1
          and _iso(current['last_bar_time'])==_iso(bars.index[j-1]),'G_REVERSE_CONFIRMED_PRIOR_LIFECYCLE_MISMATCH')
    frozen=current['frozen'];r=run_g_adapter(request)
    typed=r.evidence.get('typed_execution_archive') or {}
    _need(r.status=='COMPLETE' and typed.get('quote_prefix_sha256') and typed.get('typed_full_quote_path_sha256')
          and (synthetic or typed.get('quote_source_reference_sha256') and typed.get('cost_source_reference_sha256')),
          'G_REVERSE_CONFIRMED_ORIGINAL_TYPED_ADAPTER_UNVERIFIED')
    g=r.events.get(slot.rule)
    _need(type(g)is GEvent and g.event_id==frozen['runtime_event_id'] and g.signal_idx==slot.signal_idx
          and g.confirmation_idx==confirmation_idx and g.stop==frozen['stop'] and g.target==frozen['target']
          and g.zone_version==frozen['zone_version'] and g.target_obstacle==frozen['target_obstacle']
          and 'PATH_UNKNOWN' not in g.flags,'G_REVERSE_CONFIRMED_ORIGINAL_EVENT_OR_PLAN_CHANGED')
    # First quote must belong to the first completed post-confirmation
    # observation, never the confirmation or a future open bucket.
    confirm=pd.Timestamp(bars.index[confirmation_idx]);first_end=pd.Timestamp(bars.index[confirmation_idx+1])
    ref=pd.Timestamp(q.reference_at);cur=pd.Timestamp(q.current_at);cut=pd.Timestamp(request.cutoff)
    _need(q.quote.reference_idx==confirmation_idx+1 and confirm<ref<=first_end and cur<=cut,
          'G_REVERSE_CONFIRMED_REFERENCE_NOT_IN_FIRST_CLOSED_OBSERVATION')
    # The original actual adapter independently verified source authority,
    # clocks, complete quote/tariff and exact first quote. Rebuild its full
    # chronologically ordered tape and independently reject boundaries even
    # on sixth-bar expiry (the formal adapter no longer awards RR there).
    archive=q.quote_archive
    df=_quote_prefix(archive,{'instrument_id':slot.instrument_id},slot.timeframe,cut,synthetic)
    known=_bar_known_at(bars,confirmation_idx,explicit_clock=not synthetic,decision_clock=None if synthetic else q.confirmation_clock)
    tape=_pa_live_quote_suffix(df,archive,known,known,cut)
    _need(tape is not None and tape.evidence_sha256==typed['typed_full_quote_path_sha256'],
           'G_REVERSE_CONFIRMED_FULL_QUOTE_HISTORY_MISMATCH')
    conflict=review_live_quote_path(tape,direction=slot.direction,stop=g.stop,target=g.target,
        source=archive.source,ref_source=archive.source,ref_at=q.reference_at,ref_price=q.quote.reference_price,
        current_at=q.current_at,current_bid=q.current_bid,current_ask=q.current_ask,last_completed=known,
        known_not_before=known,cutoff=cut)
    terminal=None
    if conflict is not None and allow_verified_terminal:
        from .g_terminal_quote_v2 import verify_closed_native_terminal
        terminal=verify_closed_native_terminal(g,conflict,bars,j,q.reference_at,prior_status=current['status'])
    else:
        _need(conflict is None,'G_REVERSE_CONFIRMED_QUOTE_BOUNDARY_OR_ORDER_UNRESOLVED')
    # This is the clean subset only. No assumption about simultaneous OHLC
    # entry/target/stop or a stale/current quote after an earlier boundary.
    if terminal is not None:
        expected=terminal['status']
    elif n<6:
        plan=decision_plan_from_g_event(g,evidence=r.evidence)
        join=verify_join_for_plan(plan,allow_synthetic=synthetic)
        _need(g.status=='ELIGIBLE' and join.get('receipt_verified') is True and join.get('gate')is True,
              'G_REVERSE_CONFIRMED_ORIGINAL_CURRENT_PATH_NOT_VERIFIED')
        expected='ELIGIBLE'
    else:
        _need(g.status=='EXPIRED' and any(x.get('reason')=='POST_CONFIRM_SIX_BAR_TRACKING_EXPIRED'
               and x.get('idx')==j and x.get('history_freshness')==1 for x in g.transitions),
              'G_REVERSE_CONFIRMED_ORIGINAL_SIXTH_CLOSED_EXPIRY_UNVERIFIED')
        expected='EXPIRED'
    bar={k:float(bars.iloc[j][k]) for k in ('open','high','low','close')}
    bar.update(bar_end=_iso(bars.index[j]),is_closed=True)
    if terminal is not None:
        bar.update(terminal['advance_flags'])
    elif n==1:
        # Technical entry path verified by the original actual first quote,
        # not an order. The frozen plan entry remains None (no retroactive edit).
        bar.update(entry_touch=True,verified_entry_path=True,quote_verified=True)
    advanced=advance_event(current,[bar])
    _need(advanced['status']==expected and advanced['confirmed_age']==n and advanced['actual_fill'] is None and advanced['actual_pnl'] is None,
          'G_REVERSE_CONFIRMED_ORIGINAL_LIFECYCLE_DISAGREES')
    return {'event':advanced,'original_g_status':g.status,'closed_bar_at':bar['bar_end'],
            'decision_at':_iso(request.cutoff),'quote_reference_at':_iso(q.reference_at),
            'quote_tape_sha256':tape.evidence_sha256,'closed_terminal_proof':terminal,'technical_only':True,
            'formal_trade_eligible':None,'actual_fill':None,'actual_source_verified':not synthetic}

def _require_continuation_payload(previous,request,synthetic):
    """No later observed quote/bar revision may rewrite earlier tracking."""
    from .g_adapter import prefix_digest
    from .automatic_strategy import _quote_prefix
    old=previous.frame.bars;new=request.frame.bars
    _need(len(new)==len(old)+1 and prefix_digest(old,len(old)-1)==prefix_digest(new,len(old)-1),
          'G_REVERSE_CONFIRMED_HISTORICAL_BAR_PREFIX_CHANGED')
    qa,qb=previous.quote,request.quote
    _need(qa.quote.quote_source==qb.quote.quote_source and _iso(qa.reference_at)==_iso(qb.reference_at)
          and qa.quote.reference_price==qb.quote.reference_price and qa.quote.reference_idx==qb.quote.reference_idx,
          'G_REVERSE_CONFIRMED_ORIGINAL_REFERENCE_CHANGED')
    asset={'instrument_id':request.frame.instrument_id}
    oldq=_quote_prefix(qa.quote_archive,asset,request.frame.timeframe,pd.Timestamp(previous.cutoff),synthetic)
    newq=_quote_prefix(qb.quote_archive,asset,request.frame.timeframe,pd.Timestamp(request.cutoff),synthetic)
    _need(oldq.equals(newq.loc[newq.index<=pd.Timestamp(previous.cutoff)]),
          'G_REVERSE_CONFIRMED_HISTORICAL_QUOTE_PREFIX_CHANGED')

def _clock_identity(c):
    return (c.universe.proof_digest,c.independently_registered_review_sha256,c.source_snapshot_id,
            str(c.db_path),c.registry_scope,_iso(c.decision_at))

def verify_actual_gr_clean_confirmed_window(slot,frames,prior_clock,signal_clock,*,confirmation_clocks,prepared_requests,allow_verified_terminal=False,postconfirmation_clocks=()):
    """Replay contiguous clean confirmed closed bars using actual V2 typed requests.

    Each PreparedRequest is only a source of typed inputs; source and adapter
    verification are rerun in-process. No formal board or full inventory claim.
    """
    from .formal_v2_transport import PreparedRequest
    from .formal_v2_clock import V2SnapshotClockEvidence
    from .formal_v2_kernels import _actual_current_source
    try:
        _need(type(confirmation_clocks)is tuple and 1<=len(confirmation_clocks)<=3
              and type(prepared_requests)is tuple and 1<=len(prepared_requests)<=6,
              'G_REVERSE_CONFIRMED_CLOCK_OR_REQUEST_SCOPE')
        confirmed=derive_actual_g_reversal(slot,frames,prior_clock,signal_clock,transition_clocks=confirmation_clocks)
        _need(confirmed.get('actual_source_verified')is True and confirmed.get('event',{}).get('status')=='CONFIRMED'
              and confirmed.get('unprocessed_closed_bars')==0,'G_REVERSE_CONFIRMED_INITIAL_TECHNICAL_STATE_UNVERIFIED')
        ci=slot.signal_idx+len(confirmation_clocks);current=confirmed['event'];receipts=[];previous=None
        if allow_verified_terminal:
            _need(type(postconfirmation_clocks)is tuple and len(postconfirmation_clocks)==len(prepared_requests),
                  'G_REVERSE_CONFIRMED_EXACT_POSTCONFIRM_CLOCKS_REQUIRED')
        for n,prep in enumerate(prepared_requests,1):
            _need(type(prep)is PreparedRequest and prep.synthetic is False and prep.strategy=='G'
                  and prep.universe==signal_clock.universe,'G_REVERSE_CONFIRMED_ACTUAL_PREPARED_INPUT_REQUIRED')
            req=prep.request
            _need(req is not None and type(req.zone.clock)is V2SnapshotClockEvidence and type(req.obstacles.clock)is V2SnapshotClockEvidence
                  and type(req.quote.confirmation_clock)is V2SnapshotClockEvidence
                  and _clock_identity(req.zone.clock)==_clock_identity(prior_clock)
                  and _clock_identity(req.obstacles.clock)==_clock_identity(signal_clock)
                  and _clock_identity(req.quote.confirmation_clock)==_clock_identity(confirmation_clocks[-1]),
                  'G_REVERSE_CONFIRMED_ORIGINAL_ACTUAL_CLOCK_BINDING_MISMATCH')
            _need(req.frame.bars.equals(prep.frames[slot.timeframe]) and isinstance(req.approved_structure_frames,dict)
                  and all(k in req.approved_structure_frames and f.equals(req.approved_structure_frames[k])
                          for k,f in prep.frames.items() if k!=slot.timeframe),
                  'G_REVERSE_CONFIRMED_EXACT_STRUCTURE_FRAME_MISMATCH')
            _need(_iso(req.market_as_of)==_iso(req.frame.bars.index[-1]),'G_REVERSE_CONFIRMED_MARKET_CUTOFF_MISMATCH')
            if n<len(prepared_requests):
                next_bars=prepared_requests[n].frames[slot.timeframe]
                _need(pd.Timestamp(req.cutoff)<=pd.Timestamp(next_bars.iloc[ci+n+1]['bar_start']),
                      'G_REVERSE_CONFIRMED_DECISION_AFTER_NEXT_OBSERVATION')
            if allow_verified_terminal:
                root=postconfirmation_clocks[n-1];j=ci+n
                _need(type(root)is V2SnapshotClockEvidence and root.universe.root.snapshot_id==slot.snapshot_id
                      and root.universe.root.instrument_id==slot.instrument_id and root.universe.root.rules_hash==slot.rules_hash
                      and _iso(root.universe.root.market_as_of)==_iso(frames[slot.timeframe].index[j])==_iso(req.market_as_of)
                      and _iso(root.decision_at)==_iso(req.cutoff) and prep.db_path==root.db_path
                      and prep.registry_scope==root.registry_scope and prep.current_source_snapshot_id==(root.source_snapshot_id or slot.snapshot_id)
                      and prep.native_calendar==root.native_calendar and set(prep.frames)==set(frames)
                      and all(f.equals(frames[k].loc[frames[k].index<=frames[slot.timeframe].index[j]]) for k,f in prep.frames.items()),
                      'G_REVERSE_CONFIRMED_EXACT_POSTCONFIRM_SOURCE_CLOCK_MISMATCH')
            _actual_current_source(prep.universe.root,prep.frames,prep.db_path,prep.current_source_snapshot_id,
                    req.market_as_of,req.cutoff,prep.native_calendar)
            if previous is not None:_require_continuation_payload(previous,req,False)
            receipt=_clean_typed_confirmed_step(current,slot,req,ci,n,synthetic=False,allow_verified_terminal=allow_verified_terminal)
            current=receipt['event'];receipts.append(receipt);previous=req
            if receipt['closed_terminal_proof'] is not None:
                break
        return {**_blocked('G_REVERSE_CONFIRMED_CLEAN_TECHNICAL_COMPONENT_ONLY',False),
                'status':'CONFIRMED_TERMINAL_WINDOW_COMPONENT_VERIFIED' if receipts[-1]['closed_terminal_proof'] is not None else 'CONFIRMED_CLEAN_WINDOW_COMPONENT_VERIFIED','actual_source_verified':True,
                'event':current,'closed_bar_receipts':receipts,'unused_later_packets':len(prepared_requests)-len(receipts)}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,sqlite3.Error,OSError) as ex:return _blocked(str(ex),False)

def rehearse_gr_clean_confirmed_window(slot,confirmed_event,confirmation_idx,requests,*,allow_verified_terminal=False):
    """Original synthetic typed adapter and advance_event, without actual authority."""
    try:
        _need(type(requests)is tuple and 1<=len(requests)<=6,'G_REVERSE_CONFIRMED_CLOCK_OR_REQUEST_SCOPE')
        current=confirmed_event;receipts=[];previous=None
        for n,req in enumerate(requests,1):
            if previous is not None:_require_continuation_payload(previous,req,True)
            rec=_clean_typed_confirmed_step(current,slot,req,confirmation_idx,n,synthetic=True,allow_verified_terminal=allow_verified_terminal)
            current=rec['event'];receipts.append(rec);previous=req
            if rec['closed_terminal_proof'] is not None:
                break
        return {**_blocked('G_REVERSE_CONFIRMED_CLEAN_TECHNICAL_COMPONENT_ONLY',True),
                'status':'CONFIRMED_TERMINAL_WINDOW_REHEARSED' if receipts[-1]['closed_terminal_proof'] is not None else 'CONFIRMED_CLEAN_WINDOW_REHEARSED','event':current,'closed_bar_receipts':receipts,'unused_later_packets':len(requests)-len(receipts)}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,sqlite3.Error,OSError) as ex:return _blocked(str(ex),True)
