"""Narrow actual old fixed-v1 G slot fallback for complete genesis audit.

Never refreeze a previously admitted zone. A later slot after a proven
original earlier trigger is negative for *new birth* only if that exact
earlier canonical event is independently resolved in this same audit.
"""
import pandas as pd
from .historical_inventory import _iso,_utc,CandidateSlot
from .formal_v2_clock import V2SnapshotClockEvidence,verify_actual_clock
from .g_original_version_replay import (verify_fixed_original_version_replay,
    OldFixedVersionReplayInput,run_actual_fixed_original_version,map_actual_fixed_old_g_candidate,_map_native_proved_event,_old_origin_member)
from .current_event_candidate_v2 import _canonical
from .formal_v2_transport import PreparedRequest

OLD_G_SEED_REASONS=frozenset({'G_ORIGINAL_PRIOR_ZONE_LIFECYCLE_SEED_UNPROVED','ACTUAL_GB_ORIGINAL_LIFECYCLE_SEED_UNPROVED'})

def _need(ok,reason):
    if not ok:raise ValueError(reason)

def _old_clock_scope(slot,frames,clocks):
    """Select admitted root candidates only; old verifier rereads every one."""
    f=frames[slot.timeframe];i=slot.signal_idx
    # Work backwards from the exact current prior root to find the beginning
    # of the contiguous raw role run. A missing root or missing initial
    # previous absence cannot be converted into first admission.
    j=i-1
    while j>=30:
        c=clocks.get((slot.timeframe,_iso(f.index[j])))
        _need(type(c)is V2SnapshotClockEvidence,'OLD_G_GENESIS_ORIGINAL_ROOT_MISSING')
        matches=[m for m in c.universe.members if m.stable_id==slot.zone_id]
        if not matches:break
        _need(len(matches)==1,'OLD_G_GENESIS_UNCHANGED_ORIGINAL_MEMBER_REQUIRED')
        _old_origin_member(matches[0],slot,c.universe.root)
        j-=1
    _need(j>=29 and j+1<i-1,'OLD_G_GENESIS_ORIGINAL_ADMISSION_OUTSIDE_REVIEW')
    old={_iso(t):clocks[(slot.timeframe,_iso(t))]for t in f.index[j:i+1]}
    return f.index[j+1],old

def _earlier_accounted(slot,proof,previous_slots,previous_rows,asset):
    # Exact earlier original event from old frozen replay, not a same-zone
    # guess. Earlier slot must already have a resolved canonical state from
    # this independently executed complete-genesis run.
    t=_utc(proof.get('earlier_signal_time'))
    runtime=f"{asset['symbol']}|{slot.timeframe}|{slot.zone_id}|{slot.rule}|{slot.direction}|{proof.get('earlier_signal_time')}"
    if t is None or t>=_utc(slot.cutoff) or proof.get('earlier_runtime_event_id')!=runtime:return False
    matches=[s for s in previous_slots.values()if type(s)is CandidateSlot and
        (s.method,s.instrument_id,s.snapshot_id,s.timeframe,s.rules_hash,s.zone_id,s.zone_version,s.rule,s.direction)==
        (slot.method,slot.instrument_id,slot.snapshot_id,slot.timeframe,slot.rules_hash,slot.zone_id,slot.zone_version,slot.rule,slot.direction)
        and _utc(s.cutoff)==t and s.signal_idx==proof.get('prior_trigger_index')]
    if len(matches)!=1:return False
    old=matches[0];row=previous_rows.get(old.slot_id)or{}
    return row.get('kind') in ('PENDING','CURRENT','TERMINAL') and row.get('canonical_event_id')==_canonical(old)

def _verify_post_signal_roots(slot,frames,clocks,signal,c,*,end=None):
    f=frames[slot.timeframe];i=slot.signal_idx;previous=_utc(signal.decision_at)
    for j in range(i+1,len(f) if end is None else end+1):
        at=f.index[j];clock=clocks.get((slot.timeframe,_iso(at)))
        _need(type(clock)is V2SnapshotClockEvidence and clock.db_path==signal.db_path and clock.registry_scope==signal.registry_scope
              and clock.universe.root.rules_hash==slot.rules_hash,'OLD_G_GENESIS_POST_SIGNAL_ROOT_MISSING_OR_CUSTODY_CHANGED')
        known=_utc(clock.decision_at);deadline=min(c,_utc(f.iloc[j+1]['bar_start'])) if j+1<len(f)else c
        _need(previous<known and verify_actual_clock(clock,frames,snapshot_id=slot.snapshot_id,instrument_id=slot.instrument_id,
              timeframe=slot.timeframe,market_as_of=at,latest_decision_at=deadline)is not None,'OLD_G_GENESIS_POST_SIGNAL_ACTUAL_CLOCK_UNVERIFIED')
        previous=known

def audit_old_fixed_slot(slot,frames,asset,c,clocks,item,*,previous_slots,previous_rows):
    from .current_inventory_contexts import _row,_unknown,_candidate_row
    try:
        f=frames[slot.timeframe];last=len(f)-1;i=slot.signal_idx
        initial,old_clocks=_old_clock_scope(slot,frames,clocks)
        proof=verify_fixed_original_version_replay(slot,frames,old_clocks,initial_as_of=initial,latest_decision_at=c)
        _need(proof.get('actual_source_verified')is True,'OLD_G_GENESIS_ORIGINAL_FIXED_REPLAY_UNVERIFIED')
        if proof['status']=='NO_BIRTH_TECHNICALLY_VERIFIED' and proof.get('technical_no_birth')is True:
            return _row(slot,'NO_BIRTH','ORIGINAL_OLD_FIXED_G_NO_NEW_BIRTH',last_bar=f.index[i])
        if proof.get('reason')=='ORIGINAL_G_EARLIER_TRIGGER_EVENT_HISTORY_REQUIRED':
            if _earlier_accounted(slot,proof,previous_slots,previous_rows,asset):
                return _row(slot,'NO_BIRTH','ORIGINAL_OLD_FIXED_G_EARLIER_EVENT_ALREADY_RECOMPUTED',last_bar=f.index[i])
            return _unknown(slot,'OLD_G_GENESIS_EARLIER_EVENT_MUST_BE_INDEPENDENTLY_RESOLVED')
        _need(proof['status']=='CURRENT_FIRST_TRIGGER_VERIFIED','OLD_G_GENESIS_FIRST_TRIGGER_UNVERIFIED')
        born=proof['event'];eid=_canonical(slot)
        if i==last and born.status in ('WAIT_CONFIRM','WAIT_RETEST'):
            return _row(slot,'PENDING','ORIGINAL_OLD_FIXED_G_FIRST_TRIGGER_LATEST_CLOSE',event_id=eid,last_bar=f.index[i])
        from .g_old_terminal import old_technical_phase,prove_actual_old_closed_terminal
        from src.production.lifecycle import TERMINAL
        signal=old_clocks[slot.cutoff]
        if born.status in ('MISSED','INVALID') and born.last_status_idx==i and 'PATH_UNKNOWN'not in born.flags:
            return _row(slot,'TERMINAL','ORIGINAL_OLD_FIXED_G_TERMINAL_AT_BIRTH',event_id=eid,last_bar=f.index[i])
        phase=old_technical_phase(slot,f,proof['zone_archive'].zone,proof['obstacle_archive'].obstacles,
                                  symbol=proof['actual_symbol'],tick=proof['actual_tick_size'])
        ci=phase['confirmation_index']
        if ci is None:
            end=phase['end'];_verify_post_signal_roots(slot,frames,clocks,signal,c,end=end)
            if phase['status'] in TERMINAL:
                return _row(slot,'TERMINAL','ORIGINAL_OLD_FIXED_G_PRECONFIRM_TERMINAL',event_id=eid,last_bar=f.index[end])
            if phase['status'] in ('WAIT_CONFIRM','WAIT_RETEST') and end==last:
                return _row(slot,'PENDING','ORIGINAL_OLD_FIXED_G_PRECONFIRM_PENDING',event_id=eid,last_bar=f.index[-1])
            return _unknown(slot,'OLD_G_GENESIS_ORIGINAL_PRECONFIRM_PATH_UNVERIFIED')
        steps=item.prepared_requests if item is not None else ()
        def terminal_row():
            # Exact typed prefix from owner index; every root used must be
            # independent and no later packet is treated as a new event.
            _need(1<=len(steps)<=6 and ci+len(steps)<=last,'OLD_G_GENESIS_COMPLETE_TYPED_TERMINAL_PREFIX_REQUIRED')
            _verify_post_signal_roots(slot,frames,clocks,signal,c,end=ci+len(steps))
            term=prove_actual_old_closed_terminal(slot,frames,phase,proof,clocks,steps)
            _need(term.get('status') in TERMINAL and term.get('actual_source_verified')is True,'OLD_G_GENESIS_ORIGINAL_CLOSED_TERMINAL_UNVERIFIED')
            why='ORIGINAL_OLD_FIXED_G_TYPED_SIXTH_CLOSE' if term['status']=='EXPIRED' else 'ORIGINAL_OLD_FIXED_G_TYPED_FIRST_CLOSED_QUOTE_TERMINAL'
            return _row(slot,'TERMINAL',why,event_id=eid,last_bar=term['last_bar'])
        if last>=ci+6 or item is not None and item.prepared is None or slot.rule in ('G3','G4') and phase.get('status') in TERMINAL:
            return terminal_row()
        # Current active slot still requires independently verified exact
        # current quote/cost and native assessment, not a technical state.
        _need(item is not None and type(item.prepared)is PreparedRequest and item.freshness_evidence is not None,
              'OLD_G_GENESIS_COMPLETE_CURRENT_OR_HISTORICAL_EVENT_INPUT_MISSING')
        _verify_post_signal_roots(slot,frames,clocks,signal,c)
        p=item.prepared;q=p.request.quote
        from .historical_lifecycle_v2 import _clock_identity
        cc=q.confirmation_clock
        _need(type(cc)is V2SnapshotClockEvidence and _clock_identity(cc)==_clock_identity(clocks.get((slot.timeframe,_iso(cc.universe.root.market_as_of)))),
              'OLD_G_GENESIS_CONFIRMATION_CLOCK_MISMATCH')
        _need(ci==f.index.get_loc(_utc(cc.universe.root.market_as_of)),'OLD_G_GENESIS_NATIVE_CONFIRMATION_DISAGREES_WITH_TECHNICAL_PHASE')
        expected=tuple(f.index[ci+1:last+1])
        _need(i<ci<=last and 0<=last-ci<6,'OLD_G_GENESIS_CONFIRMED_EVENT_NOT_CURRENT')
        steps=item.prepared_requests
        _need((not expected and not steps and slot.rule in ('G3','G4')) or
              (len(steps)==len(expected)and steps and steps[-1]is p),'OLD_G_GENESIS_COMPLETE_POSTCONFIRM_INPUT_TAPE_REQUIRED')
        for step,t in zip(steps[:-1],expected):
            # Every intermediate step uses its own independently admitted
            # current source and original native event. It must remain live;
            # a later packet cannot revive a previously failed/terminal step.
            _need(type(step)is PreparedRequest and step.synthetic is False and _utc(step.frames[slot.timeframe].index[-1])==_utc(t)
                  and step.request.quote is not None and _clock_identity(step.request.quote.confirmation_clock)==_clock_identity(cc),
                  'OLD_G_GENESIS_POSTCONFIRM_TYPED_STEP_MISMATCH')
            step_clock=clocks[(slot.timeframe,_iso(t))]
            _need(_utc(step.request.cutoff)==_utc(step_clock.decision_at) and step.current_source_snapshot_id==(step_clock.source_snapshot_id or slot.snapshot_id)
                  and step.db_path==step_clock.db_path and step.registry_scope==step_clock.registry_scope
                  and step.native_calendar==step_clock.native_calendar,'OLD_G_GENESIS_POSTCONFIRM_SOURCE_MISMATCH')
            inp=OldFixedVersionReplayInput(slot,step.frames,old_clocks,initial,step.request.cutoff,step.request,step.current_source_snapshot_id,step.native_calendar)
            run=run_actual_fixed_original_version(inp)
            try:_map_native_proved_event(slot,run,asset=asset,frame=step.frames[slot.timeframe])
            except (ValueError,TypeError,AttributeError,KeyError,IndexError):
                return terminal_row()
        inputs=OldFixedVersionReplayInput(slot,frames,old_clocks,initial,c,p.request,p.current_source_snapshot_id,p.native_calendar)
        r=map_actual_fixed_old_g_candidate(slot,p,inputs,item.freshness_evidence,frames=frames,asset=asset,cutoff=c)
        if r.get('actual_current_event_verified')is True:return _candidate_row(slot,r,f.index[-1])
        # Failed current native evaluation may be a true historical terminal;
        # only independently ordered exact closed native quote proof can
        # certify it. Otherwise retain the original current failure.
        if steps:
            try:return terminal_row()
            except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,OSError):pass
        return _unknown(slot,r.get('reason','OLD_G_GENESIS_CURRENT_NATIVE_EVENT_UNVERIFIED'))
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,OSError)as e:
        return _unknown(slot,str(e)if type(e)is ValueError and str(e).isascii()and str(e).replace('_','').isalnum()else 'OLD_G_GENESIS_SLOT_CONTRACT_REJECTED')
