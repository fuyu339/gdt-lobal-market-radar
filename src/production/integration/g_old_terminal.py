"""Independent old fixed original G technical and clean sixth-close lifecycle.

No quote is invented for a preconfirmation termination. A postconfirmation
expiry requires every original typed quote/cost step and original transition.
"""
from dataclasses import replace
from math import isfinite
from .historical_inventory import _iso,_utc
from src.production.g import replay_g
from src.production.lifecycle import make_event,advance_event,DEFAULT_TTL,TERMINAL

def need(ok,reason):
    if not ok:raise ValueError(reason)

def old_technical_phase(slot,bars,zone,obstacles,*,symbol,tick):
    """Original technical prefixes, to first C or preconfirmation terminal."""
    i=slot.signal_idx;last=len(bars)-1
    need(zone.frozen_idx<i-1 and zone.zone_id==slot.zone_id and zone.version==slot.zone_version,'OLD_G_TERMINAL_ORIGIN_MISMATCH')
    if slot.rule in ('G3','G4'):
        from .gb_lifecycle_phase_v2 import replay_phase_v2
        phase=replay_phase_v2(bars,zone,obstacles,instrument_id=slot.instrument_id,instrument=symbol,timeframe=slot.timeframe,
            tick_size=tick,path=slot.rule,expected_bar_ends=bars.index,obstacles_complete=True)
        need(phase.get('phase_clock_verified')is True and phase.get('breakout_index')==i,'OLD_G_TERMINAL_GB_ORIGINAL_PHASE_UNKNOWN')
        return {'status':phase['status'],'end':phase['last_processed_index'],'confirmation_index':phase['confirmation_index'],
            'phase':phase,'event':phase['canonical_birth_v1']}
    need(slot.rule in ('G1','G2'),'OLD_G_TERMINAL_RULE_MISMATCH')
    def replay(j):
        return replay_g(bars.iloc[:j+1],zone,obstacles,instrument=symbol,timeframe=slot.timeframe,tick_size=tick,
                        history_complete=True,obstacles_complete=True)[slot.rule]
    born=replay(i)
    need(born.signal_idx==i and born.event_id and born.status=='WAIT_CONFIRM' and all(born.gates.get(k)is True for k in ('history','zone','timeframe','trigger','target'))
        and all(type(x)in(int,float)and isfinite(x)and x>0 for x in (born.stop,born.target)),'OLD_G_TERMINAL_GR_BIRTH_UNKNOWN')
    frozen={'entry':None,'entry_style':None,'stop':born.stop,'target':born.target,'zone_version':zone.version,
            'zone_lower':zone.lower,'zone_upper':zone.upper,'target_obstacle':born.target_obstacle,'target_geometry':born.target_geometry,
            'runtime_event_id':born.event_id,'signal_idx':i,'slot_id':slot.slot_id}
    event=make_event(instrument=slot.instrument_id,timeframe=slot.timeframe,zone_id=slot.zone_id,strategy=slot.rule,
        direction=slot.direction,signal_time=slot.cutoff,frozen=frozen,ttl=DEFAULT_TTL['GR_WAIT_CONFIRM'],status='WAIT_CONFIRM')
    j=i;ci=None
    for j in range(i+1,min(last,i+DEFAULT_TTL['GR_WAIT_CONFIRM'])+1):
        g=replay(j)
        need((g.signal_idx,g.event_id,g.stop,g.target,g.target_obstacle,g.target_geometry)==(i,born.event_id,born.stop,born.target,born.target_obstacle,born.target_geometry)
             and 'PATH_UNKNOWN'not in g.flags,'OLD_G_TERMINAL_GR_ORIGINAL_BARRIER_OR_ORDER_UNKNOWN')
        if g.confirmation_idx==j:expected='CONFIRMED';flags={'strategy_confirmation_verified':True};ci=j
        elif g.confirmation_idx is None and g.status in ('WAIT_CONFIRM','INVALID','MISSED','EXPIRED'):expected=g.status;flags={'invalidated':True}if g.status=='INVALID'else {}
        else:raise ValueError('OLD_G_TERMINAL_GR_PREFIX_TRANSITION_UNSUPPORTED')
        bar={k:float(bars.iloc[j][k])for k in ('open','high','low','close')}
        event=advance_event(event,[dict(bar,bar_end=_iso(bars.index[j]),is_closed=True,**flags)])
        need(event['status']==expected and _utc(event['last_bar_time'])==_utc(bars.index[j]),'OLD_G_TERMINAL_GR_CANONICAL_PARITY_FAILED')
        if expected!='WAIT_CONFIRM':break
    return {'status':event['status'],'end':j,'confirmation_index':ci,'event':event}

def _bound_step(slot,step,proof,clock,frames,t):
    """No caller result: exact actual typed request; prior verified old archives."""
    from .formal_v2_transport import PreparedRequest
    from .g_original_version_replay import _typed_request_binding
    from .formal_v2_kernels import _actual_current_source
    from .formal_v2_clock import V2SnapshotClockEvidence
    q=step.request;f=_typed_request_binding(slot,step.frames,q,q.cutoff,synthetic=False)
    zone,obs=proof['zone_archive'],proof['obstacle_archive']
    need(type(step)is PreparedRequest and step.synthetic is False and step.strategy=='G'
        and type(clock)is V2SnapshotClockEvidence and step.universe==obs.clock.universe
        and step.db_path==clock.db_path and step.registry_scope==clock.registry_scope
        and step.current_source_snapshot_id==(clock.source_snapshot_id or slot.snapshot_id)
        and step.native_calendar==clock.native_calendar and _utc(q.cutoff)==_utc(clock.decision_at)
        and _utc(f.bars.index[-1])==_utc(t) and set(step.frames)==set(frames)
        and all(v.equals(frames[k].loc[frames[k].index<=t])for k,v in step.frames.items()),'OLD_G_TERMINAL_POSTCONFIRM_SOURCE_MISMATCH')
    need(q.zone.proof_id in (slot.zone_freeze_proof_id,zone.proof_id) and replace(q.zone.zone,frozen_idx=zone.zone.frozen_idx)==zone.zone
        and q.obstacles.proof_id==obs.proof_id and q.obstacles.obstacles==obs.obstacles
        and q.tick_size==proof['actual_tick_size'] and f.symbol==proof['actual_symbol'],'OLD_G_TERMINAL_POSTCONFIRM_ORIGINAL_ARCHIVE_MISMATCH')
    _actual_current_source(step.universe.root,step.frames,step.db_path,step.current_source_snapshot_id,q.market_as_of,q.cutoff,step.native_calendar)
    return replace(q,zone=zone,obstacles=obs,approved_structure_frames=step.frames)

def _old_closed_native_window(slot,phase,requests,*,synthetic,allow_verified_terminal=False):
    """Original verified native step helpers, exact immutable old origin.

    A short tape is not a current or terminal result unless original native
    terminal and first closed quote agree. The ordinary clean sixth route
    retains its six-step requirement. No progression after first terminal.
    """
    from .historical_lifecycle_v2 import _clean_typed_confirmed_step,_require_continuation_payload
    from .gb_confirmed_quote_v2 import _step
    ci=phase['confirmation_index'];supplied=len(requests)
    need(type(ci)is int and 1<=supplied<=6 and (allow_verified_terminal or supplied==6),
         'OLD_G_TERMINAL_EXACT_SIX_TYPED_STEPS_REQUIRED')
    old=requests[0].zone.zone.frozen_idx;need(old<slot.signal_idx-1,'OLD_G_TERMINAL_ORIGINAL_FREEZE_REQUIRED')
    previous=None;receipts=[];native_status=None
    if slot.rule in ('G1','G2'):
        event=phase['event'];need(event['status']=='CONFIRMED' and event['confirmed_age']==0,'OLD_G_TERMINAL_GR_CONFIRMED_ROOT_REQUIRED')
        for n,q in enumerate(requests,1):
            need(q.zone.zone==requests[0].zone.zone and q.obstacles.obstacles==requests[0].obstacles.obstacles,'OLD_G_TERMINAL_ORIGINAL_ARCHIVE_REVISED')
            if previous is not None:_require_continuation_payload(previous,q,synthetic)
            receipt=_clean_typed_confirmed_step(event,slot,q,ci,n,synthetic=synthetic,allow_verified_terminal=allow_verified_terminal)
            receipts.append(receipt);event=receipt['event'];previous=q
            if receipt.get('closed_terminal_proof') is not None:
                need(event['status'] in ('INVALID','COMPLETED','MISSED') and event['status']==receipt['closed_terminal_proof']['status']
                     and event['confirmed_age']==n and event['actual_fill'] is None and event['actual_pnl'] is None,
                     'OLD_G_TERMINAL_ORIGINAL_GR_CLOSED_TERMINAL_UNVERIFIED')
                native_status=event['status'];break
        if native_status is None:
            need(event['status']=='EXPIRED' and event['confirmed_age']==6 and receipts[-1]['original_g_status']=='EXPIRED',
                 'OLD_G_TERMINAL_ORIGINAL_GR_SIXTH_NOT_PROVED')
            native_status='EXPIRED'
    else:
        ph=phase['phase']
        if allow_verified_terminal and ph.get('status')in ('INVALID','COMPLETED','MISSED'):
            n=ph['last_processed_index']-ci
            need(1<=n<=supplied and ph.get('confirmed_age')==n,'OLD_G_TERMINAL_ORIGINAL_GB_CLOSED_PHASE_UNVERIFIED')
            requests=requests[:n]
        else:
            need(ph.get('status')=='EXPIRED' and ph.get('confirmed_age')==6 and ph.get('last_processed_index')==ci+6 and supplied==6,
                 'OLD_G_TERMINAL_ORIGINAL_GB_SIXTH_PHASE_NOT_PROVED')
        for n,q in enumerate(requests,1):
            receipt=_step(q,ph,n,previous,synthetic=synthetic,original_frozen_idx=old,allow_verified_terminal=allow_verified_terminal)
            receipts.append(receipt);previous=q
            if receipt.get('closed_terminal_proof') is not None:
                need(n==len(requests) and receipt['original_status']==receipt['closed_terminal_proof']['status'],
                     'OLD_G_TERMINAL_ORIGINAL_GB_CLOSED_TERMINAL_UNVERIFIED')
                native_status=receipt['original_status'];break
        if native_status is None:
            need(receipts[-1]['original_status']=='EXPIRED'and receipts[-1]['confirmed_age']==6,'OLD_G_TERMINAL_ORIGINAL_GB_SIXTH_NOT_PROVED')
            native_status='EXPIRED'
    n=len(receipts);last=requests[n-1].frame.bars.index[ci+n]
    return {'status':native_status,'last_bar':last,'receipts':tuple(receipts),'unused_later_packets':supplied-n,
            'actual_source_verified':not synthetic,'technical_only':True,'actual_fill':None,'actual_pnl':None}

def clean_old_sixth_window(slot,phase,requests,*,synthetic):
    """Original complete clean six-step contract, unchanged default."""
    return _old_closed_native_window(slot,phase,requests,synthetic=synthetic)

def old_closed_terminal_window(slot,phase,requests,*,synthetic):
    """Old bound native terminal proof; cannot promote a short active tape."""
    return _old_closed_native_window(slot,phase,requests,synthetic=synthetic,allow_verified_terminal=True)

def prove_actual_old_closed_terminal(slot,frames,phase,proof,clocks,steps,*,allow_verified_terminal=True):
    """Proof/phase obtained only from immediately executed actual slot."""
    from .historical_lifecycle_v2 import _clock_identity
    f=frames[slot.timeframe];ci=phase['confirmation_index'];n=len(steps)
    need(type(ci)is int and type(steps)is tuple and 1<=n<=6 and ci+n<len(f) and (allow_verified_terminal or n==6),
         'OLD_G_TERMINAL_EXACT_TYPED_TAPE_MISSING')
    cc=clocks[slot.timeframe,_iso(f.index[ci])]
    requests=[]
    # GB phase supplies exact first terminal index. Do not require post-
    # terminal packet data, but never truncate a required earlier step.
    if allow_verified_terminal and slot.rule in ('G3','G4') and phase['phase'].get('status') in ('INVALID','COMPLETED','MISSED'):
        end=phase['phase']['last_processed_index']-ci
        need(1<=end<=n,'OLD_G_TERMINAL_ORIGINAL_GB_CLOSED_PHASE_UNVERIFIED')
        n=end
    for step,t in zip(steps[:n],f.index[ci+1:ci+n+1]):
        req=_bound_step(slot,step,proof,clocks[slot.timeframe,_iso(t)],frames,t)
        need(_clock_identity(req.quote.confirmation_clock)==_clock_identity(cc),'OLD_G_TERMINAL_ORIGINAL_CONFIRMATION_CLOCK_CHANGED')
        requests.append(req)
    fn=old_closed_terminal_window if allow_verified_terminal else clean_old_sixth_window
    return fn(slot,phase,tuple(requests),synthetic=False)

def prove_actual_old_sixth(slot,frames,phase,proof,clocks,steps):
    return prove_actual_old_closed_terminal(slot,frames,phase,proof,clocks,steps,allow_verified_terminal=False)
