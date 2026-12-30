"""Actual original G-B clean quote-qualified confirmed window (technical only).

Uses the independent two-phase GB projection; NEVER advances V1 age over
B→C. No transaction/A authority, no fill, no score/RR mutation. Other
terminal/ambiguous paths remain unknown in this deliberately clean subset.
"""
import sqlite3
import pandas as pd
from src.production.g import GEvent,replay_g
from src.production.integration.gb_actual_phase_v2 import project_actual_gb,_source_tick
from src.production.integration.gb_lifecycle_phase_v2 import replay_phase_v2
from src.production.integration.g_adapter import GAdapterInput,run_g_adapter,prefix_digest,decision_plan_from_g_event
from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence
from src.production.integration.formal_v2_transport import PreparedRequest
from src.production.integration.formal_v2_kernels import _actual_current_source
from src.production.integration.formal_rr_join import verify_join_for_plan
from src.production.integration.automatic_strategy import _quote_prefix,_bar_known_at,_pa_live_quote_suffix
from src.production.lifecycle.live_quote_path import review_live_quote_path

def need(v,r):
    if not v:raise ValueError(r)
def _utc(x):
    t=pd.Timestamp(x)
    need(not pd.isna(t) and t.tz is not None,'GB_QUOTE_CLOCK_UNAWARE')
    return t.tz_convert('UTC')
def _iso(x):return _utc(x).isoformat()
def _clock_key(c):
    need(type(c)is V2SnapshotClockEvidence,'GB_ACTUAL_TYPED_CLOCK_REQUIRED')
    return (c.universe.proof_digest,c.independently_registered_review_sha256,c.source_snapshot_id,
            str(c.db_path),c.registry_scope,_iso(c.decision_at))
def _blocked(r):
    return {'schema':'GDT_GB_CONFIRMED_QUOTE_V2','status':'UNKNOWN','reason':r,'M5':'LOCKED',
            'actual_source_verified':False,'formal_exhaustive':False,'formal_trade_eligible':None,
            'live_inventory_ready':False,'actual_fill':None,'actual_pnl':None,'closed_bar_receipts':[]}
def _step(req,phase,n,previous,*,synthetic,original_frozen_idx=None,allow_verified_terminal=False):
    ci=phase['confirmation_index'];bi=phase['breakout_index'];f=req.frame;b=f.bars;j=ci+n;q=req.quote
    frozen=phase['canonical_birth_v1']['frozen'];birth=phase['canonical_birth_v1']
    need(type(req)is GAdapterInput and req.synthetic_fixture is synthetic and req.path==birth['strategy']
         and f.instrument_id==birth['instrument_id'] and f.timeframe==birth['timeframe']
         and len(b)==j+1 and 1<=n<=6 and q is not None and q.quote_archive is not None and q.timed_cost is not None,
         'GB_CONFIRMED_SCOPE_OR_TYPED_QUOTE_MISSING')
    z=req.zone.zone
    expected_freeze=bi-1 if original_frozen_idx is None else original_frozen_idx
    need(type(expected_freeze)is int and 0<=expected_freeze<=bi-1,'GB_CONFIRMED_ORIGINAL_FREEZE_INDEX_INVALID')
    need((z.zone_id,z.version,z.lower,z.upper,z.frozen_idx)==(birth['zone_id'],frozen['zone_version'],frozen['zone_lower'],frozen['zone_upper'],expected_freeze)
         and req.obstacles.complete is True and req.obstacles.signal_index==bi,'GB_CONFIRMED_ORIGINAL_ZONE_OR_OBSTACLE_SCOPE_MISMATCH')
    result=run_g_adapter(req);typed=result.evidence.get('typed_execution_archive') or {}
    need(result.status=='COMPLETE' and typed.get('quote_prefix_sha256') and typed.get('typed_full_quote_path_sha256')
         and (synthetic or (typed.get('quote_source_reference_sha256') and typed.get('cost_source_reference_sha256'))),
         'GB_CONFIRMED_ORIGINAL_TYPED_ADAPTER_UNVERIFIED')
    g=result.events.get(req.path)
    need(type(g)is GEvent and g.event_id==phase['original_event_id'] and g.breakout_idx==bi and g.confirmation_idx==ci
         and g.pre_stop==g.stop==frozen['stop'] and g.target==frozen['target'] and g.target is not None
         and g.zone_version==z.version and 'PATH_UNKNOWN' not in g.flags,
         'GB_CONFIRMED_ORIGINAL_EVENT_OR_FROZEN_PLAN_CHANGED')
    # Independently match original obstacle ID as well as its numeric target.
    at_b=replay_g(b.iloc[:bi+1],z,req.obstacles.obstacles,instrument=f.symbol,timeframe=f.timeframe,
                tick_size=req.tick_size,obstacles_complete=True,history_complete=True)[req.path]
    need(at_b.event_id==g.event_id and at_b.target_obstacle is not None and at_b.target_obstacle==g.target_obstacle
         and at_b.pre_stop==g.pre_stop and at_b.target==g.target,'GB_CONFIRMED_BARRIER_ID_OR_VALUE_CHANGED')
    known=_bar_known_at(b,ci,explicit_clock=not synthetic,decision_clock=None if synthetic else q.confirmation_clock)
    ref=_utc(q.reference_at);cut=_utc(req.cutoff);cur=_utc(q.current_at)
    need(q.quote.reference_idx==ci+1 and _utc(known)<ref<=_utc(b.index[ci+1]) and cur<=cut,
         'GB_CONFIRMED_FIRST_QUOTE_SCOPE_UNVERIFIED')
    df=_quote_prefix(q.quote_archive,{'instrument_id':f.instrument_id},f.timeframe,cut,synthetic)
    tape=_pa_live_quote_suffix(df,q.quote_archive,known,known,cut)
    need(tape is not None and tape.evidence_sha256==typed['typed_full_quote_path_sha256'],
         'GB_CONFIRMED_FULL_QUOTE_HISTORY_MISMATCH')
    if previous is not None:
        old=previous.frame.bars;oq=previous.quote
        need(prefix_digest(old,len(old)-1)==prefix_digest(b,len(old)-1)
             and len(b)==len(old)+1 and _utc(previous.cutoff)<=cut,
             'GB_CONFIRMED_PREVIOUS_PREFIX_CHANGED')
        need(oq.quote.quote_source==q.quote.quote_source and _iso(oq.reference_at)==_iso(q.reference_at)
             and oq.quote.reference_price==q.quote.reference_price and oq.quote.reference_idx==q.quote.reference_idx
             and previous.zone.zone==z and previous.obstacles.obstacles==req.obstacles.obstacles,
             'GB_CONFIRMED_ORIGINAL_REFERENCE_OR_ARCHIVE_CHANGED')
        oldquotes=_quote_prefix(oq.quote_archive,{'instrument_id':f.instrument_id},f.timeframe,_utc(previous.cutoff),synthetic)
        need(oldquotes.equals(df.loc[df.index<=_utc(previous.cutoff)]),'GB_CONFIRMED_HISTORICAL_QUOTE_PREFIX_CHANGED')
    conflict=review_live_quote_path(tape,direction=g.direction,stop=g.stop,target=g.target,
            source=q.quote_archive.source,ref_source=q.quote_archive.source,ref_at=q.reference_at,ref_price=q.quote.reference_price,
            current_at=q.current_at,current_bid=q.current_bid,current_ask=q.current_ask,last_completed=known,
            known_not_before=known,cutoff=cut)
    terminal=None
    if conflict is not None and allow_verified_terminal:
        from .g_terminal_quote_v2 import verify_closed_native_terminal
        terminal=verify_closed_native_terminal(g,conflict,b,j,q.reference_at,prior_status='CONFIRMED' if n==1 else 'ELIGIBLE')
        # GB two-phase OHLC projection may see a target before quote
        # admission and call it COMPLETED; only exact original native
        # typed quote evidence determines MISSED vs COMPLETED here.
        need(phase['last_processed_index']==j and (phase['status']==terminal['status'] or
             phase['status']=='COMPLETED' and terminal['status']=='MISSED'),
             'GB_CONFIRMED_TERMINAL_PHASE_OR_NATIVE_DISAGREEMENT')
    else:
        need(conflict is None,'GB_CONFIRMED_QUOTE_BOUNDARY_OR_ORDER_UNRESOLVED')
    if terminal is not None:
        pass
    elif n<6:
        plan=decision_plan_from_g_event(g,evidence=result.evidence)
        rr=verify_join_for_plan(plan,allow_synthetic=synthetic)
        need(g.status=='ELIGIBLE' and rr.get('receipt_verified') is True and rr.get('gate') is True,
             'GB_CONFIRMED_TYPED_ORIGINAL_PATH_NOT_VERIFIED')
    else:
        need(g.status=='EXPIRED' and any(x.get('reason')=='POST_CONFIRM_SIX_BAR_TRACKING_EXPIRED' and x.get('idx')==j
            and x.get('history_freshness')==1 for x in g.transitions),'GB_CONFIRMED_ORIGINAL_SIXTH_EXPIRY_UNVERIFIED')
    return {'confirmed_age':n,'wait_retest_age':ci-bi,'original_status':g.status,'closed_bar_at':_iso(b.index[j]),
            'quote_reference_at':ref.isoformat(),'decision_at':cut.isoformat(),'quote_tape_sha256':tape.evidence_sha256,'closed_terminal_proof':terminal,
            'actual_source_verified':not synthetic,'technical_only':True,'actual_fill':None,'formal_trade_eligible':None}

def _consume(phase,requests,*,synthetic,allow_verified_terminal=False):
    need(phase.get('phase_clock_verified') is True and type(phase.get('confirmation_index'))is int
         and phase.get('canonical_birth_v1',{}).get('status')=='WAIT_RETEST'
         and 1<=len(requests)<=6,'GB_CONFIRMED_PHASE_OR_SCOPE_UNVERIFIED')
    ci=phase['confirmation_index'];supplied=len(requests);n=supplied
    if allow_verified_terminal and phase['status'] in ('INVALID','COMPLETED','MISSED'):
        terminal_n=phase['last_processed_index']-ci
        need(1<=terminal_n<=n,'GB_CONFIRMED_TERMINAL_CLOSED_PREFIX_REQUIRED')
        # All earlier causal packets must still be independently verified.
        # The original technical projection is terminal; packets after
        # that bar cannot revive it and need not be used for its proof.
        requests=requests[:terminal_n];n=terminal_n
    need(phase['last_processed_index']==ci+n and phase['confirmed_age']==n
         and (phase['status']==('EXPIRED' if n==6 else 'WAIT_ENTRY') or
              allow_verified_terminal and phase['status'] in ('INVALID','COMPLETED','MISSED')),
         'GB_CONFIRMED_TECHNICAL_PROJECTION_NOT_CLEAN')
    out=[];prev=None
    for age,req in enumerate(requests,1):
        out.append(_step(req,phase,age,prev,synthetic=synthetic,allow_verified_terminal=allow_verified_terminal));prev=req
        if out[-1]['closed_terminal_proof'] is not None:
            need(age==n,'GB_CONFIRMED_TERMINAL_PHASE_INDEX_MISMATCH');break
    return {**_blocked('CLEAN_TECHNICAL_COMPONENT_ONLY_NO_TRANSACTION'),
            'status':(('SYNTHETIC_TERMINAL_GB_WINDOW' if synthetic else 'ACTUAL_TERMINAL_GB_WINDOW_COMPONENT')
                      if out[-1]['closed_terminal_proof'] is not None else ('SYNTHETIC_CLEAN_GB_WINDOW' if synthetic else 'ACTUAL_CLEAN_GB_WINDOW_COMPONENT')),
            'actual_source_verified':not synthetic,'closed_bar_receipts':out,'confirmed_age':n,
            'wait_retest_age':phase['wait_retest_age'],'original_status':out[-1]['original_status'],'unused_later_packets':supplied-len(out)}

def rehearse_gb_clean_confirmed_window(requests,*,allow_verified_terminal=False):
    """No actual admission; recompute the technical seed from same fixtures."""
    try:
        need(type(requests)is tuple and 1<=len(requests)<=6 and all(type(x)is GAdapterInput and x.synthetic_fixture is True for x in requests),
             'GB_SYNTHETIC_TYPED_REQUEST_REQUIRED')
        r=requests[-1];f=r.frame
        phase=replay_phase_v2(f.bars,r.zone.zone,r.obstacles.obstacles,instrument_id=f.instrument_id,instrument=f.symbol,
                             timeframe=f.timeframe,tick_size=r.tick_size,path=r.path,expected_bar_ends=f.bars.index,
                             obstacles_complete=r.obstacles.complete)
        return _consume(phase,requests,synthetic=True,allow_verified_terminal=allow_verified_terminal)
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError) as ex:return _blocked(str(ex) if type(ex)is ValueError else 'GB_SYNTHETIC_CLEAN_WINDOW_UNVERIFIED')

def verify_actual_gb_clean_confirmed_window(slot,frames,clocks,*,prepared_requests,latest_decision_at,allow_verified_terminal=False):
    """Exact in-process replay with actual V2 sources; no caller phase JSON."""
    try:
        need(type(prepared_requests)is tuple and 1<=len(prepared_requests)<=6 and all(type(x)is PreparedRequest and
             x.synthetic is False and x.strategy=='G' for x in prepared_requests),'GB_ACTUAL_PREPARED_REQUEST_REQUIRED')
        projected=project_actual_gb(slot,frames,clocks,latest_decision_at=latest_decision_at)
        need(projected['actual_clock_binding_verified'] is True,'GB_ACTUAL_ORIGINAL_PHASE_OR_CLOCK_UNKNOWN')
        phase=projected['phase_projection'];b=frames[slot.timeframe];bi=phase['breakout_index'];ci=phase['confirmation_index']
        need(type(ci)is int and len(b)==ci+len(prepared_requests)+1,'GB_ACTUAL_EXACT_CONFIRMATION_WINDOW_REQUIRED')
        a=clocks[_iso(b.index[bi-1])];s=clocks[_iso(b.index[bi])];c=clocks[_iso(b.index[ci])]
        _,tick=_source_tick(s,slot,frames,b.index[bi],_utc(s.decision_at))
        requests=[]
        for n,prep in enumerate(prepared_requests,1):
            req=prep.request;j=ci+n;root=clocks[_iso(b.index[j])]
            need(prep.universe==s.universe and req.path==slot.rule and req.tick_size==tick
                 and _clock_key(req.zone.clock)==_clock_key(a) and _clock_key(req.obstacles.clock)==_clock_key(s)
                 and _clock_key(req.quote.confirmation_clock)==_clock_key(c),'GB_ACTUAL_ORIGINAL_CLOCK_BINDING_MISMATCH')
            need(_utc(req.market_as_of)==_utc(b.index[j]) and _utc(req.cutoff)==_utc(root.decision_at)
                 and prep.db_path==root.db_path and prep.registry_scope==root.registry_scope
                 and prep.current_source_snapshot_id==(root.source_snapshot_id or slot.snapshot_id)
                 and prep.native_calendar==root.native_calendar and req.frame.bars.equals(prep.frames[slot.timeframe])
                 and set(prep.frames)==set(frames) and all(f.equals(frames[k].loc[frames[k].index<=b.index[j]])
                   for k,f in prep.frames.items()) and isinstance(req.approved_structure_frames,dict)
                 and all(k in req.approved_structure_frames and f.equals(req.approved_structure_frames[k]) for k,f in prep.frames.items() if k!=slot.timeframe),
                 'GB_ACTUAL_CLOSED_PREFIX_OR_DECISION_SCOPE_MISMATCH')
            _actual_current_source(prep.universe.root,prep.frames,prep.db_path,prep.current_source_snapshot_id,
                    req.market_as_of,req.cutoff,prep.native_calendar)
            requests.append(req)
        return _consume(phase,tuple(requests),synthetic=False,allow_verified_terminal=allow_verified_terminal)
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError,sqlite3.Error,OSError) as ex:
        return _blocked(str(ex) if type(ex)is ValueError else 'GB_ACTUAL_TYPED_WINDOW_UNVERIFIED')
