"""One actual current event -> original typed candidate, never an inventory.

All production paths re-read current freshness, immutable original clocks,
full typed execution evidence and chronological lifecycle. A caller-supplied
event/result, status flag, or detached RR cannot establish a candidate.
"""
from collections.abc import Mapping
import sqlite3
import pandas as pd
from .historical_inventory import CandidateSlot,VerifiedCalendar,_digest,_utc,_iso
from .formal_v2_transport import PreparedRequest
from .formal_v2_clock import V2SnapshotClockEvidence
from .formal_v2_kernels import _actual_current_source
from .pa_adapter import historical_prefix_digests
from src.production.structure.formal_replay import _availability_digests
from src.production.structure.formal_current_freshness import (CurrentFreshnessEvidence,verify_actual_current_freshness,parse_registered)
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest
from src.production.structure.formal_obstacle_v2 import PERIODS
from src.production.decisions import assess_plan
from src.production.lifecycle import make_event
from .formal_rr_join import verify_join_for_plan

def _need(ok,reason):
    if not ok:raise ValueError(reason)

def _out(reason,**extra):
    return {'status':'UNKNOWN','reason':reason,'candidate':None,'actual_current_event_verified':False,
        'formal_exhaustive':False,'live_inventory_ready':False,'formal_A_board_complete':False,'M5':'LOCKED',**extra}

def _scope(slot,prepared,asset,frames,cutoff):
    from src.production.__main__ import rule_hash
    from src.production.data.pipeline import load_config
    _need(type(slot)is CandidateSlot and type(prepared)is PreparedRequest and prepared.synthetic is False
          and prepared.universe.root.lane=='ACTUAL_REVIEW_ONLY'
          and prepared.strategy==slot.method and slot.direction in ('long','short'),
          'CURRENT_EVENT_ACTUAL_TYPED_REQUEST_REQUIRED')
    r=prepared.universe.root
    _need(slot.rules_hash==r.rules_hash==rule_hash() and slot.instrument_id==r.instrument_id==asset.get('instrument_id')
          and slot.snapshot_id==r.snapshot_id and slot.timeframe==r.execution_timeframe
          and _utc(slot.cutoff)==_utc(r.market_as_of) and prepared.asset==asset,
          'CURRENT_EVENT_EXACT_LOGICAL_ASSET_SIGNAL_RULES_SCOPE')
    canonical=[a for a in load_config()[0]['instruments'] if a['instrument_id']==slot.instrument_id]
    _need(len(canonical)==1 and all(asset.get(k)==v for k,v in canonical[0].items())
          and slot.timeframe in asset.get('required_execution',()),'CURRENT_EVENT_CANONICAL_ASSET_SCOPE')
    _need(set(frames)==set(PERIODS)==set(prepared.frames) and all(frames[k].equals(v) for k,v in prepared.frames.items()),
          'CURRENT_EVENT_EXACT_CURRENT_FRAMES_REQUIRED')
    c=_utc(cutoff);f=frames[slot.timeframe];i=slot.signal_idx
    _need(c is not None and c<=pd.Timestamp.now(tz='UTC') and type(i)is int and 1<=i<len(f)
          and _utc(f.index[i])==_utc(slot.cutoff) and _utc(f.index[-1])<=c
          and f.index.is_unique and f.index.is_monotonic_increasing,
          'CURRENT_EVENT_CURRENT_OR_SIGNAL_CLOCK_INVALID')
    payload=[slot.method,slot.instrument_id,slot.snapshot_id,slot.timeframe,slot.cutoff,slot.rules_hash,slot.direction,slot.rule,
             slot.prior_as_of,slot.zone_id,slot.zone_version]
    _need(slot.slot_id==_digest(payload),'CURRENT_EVENT_EXACT_SLOT_ID_MISMATCH')
    actual_decision=_utc(prepared.as_of if slot.method=='PA' else prepared.request.cutoff)
    _need(actual_decision==c and prepared.current_source_snapshot_id is not None,
          'CURRENT_EVENT_ACTUAL_DECISION_OR_SOURCE_ID_MISMATCH')
    return c,f

def _fresh(prepared,frames,slot,c,evidence):
    _need(type(evidence)is CurrentFreshnessEvidence,'CURRENT_EVENT_INDEPENDENT_FRESHNESS_REQUIRED')
    market=max(_utc(f.index[-1]) for f in frames.values())
    if slot.method=='G':
        _need(_utc(prepared.request.market_as_of)==market,'CURRENT_EVENT_G_CURRENT_MARKET_PREFIX_MISMATCH')
    q=ActualAttentionRequest(prepared.db_path,prepared.current_source_snapshot_id,slot.instrument_id,slot.timeframe,market,c)
    verdict=verify_actual_current_freshness(q,evidence,native_calendar=prepared.native_calendar)
    _need(verdict.get('source_authority_verified')is True and verdict.get('actual_latest_market_verified')is True
          and _utc(verdict.get('analysis_at'))==c and _utc(verdict.get('market_as_of'))==market,
          'CURRENT_EVENT_ACTUAL_LATEST_MARKET_UNVERIFIED')
    record=parse_registered(evidence)
    _need(record['source_prefix_digests']==historical_prefix_digests(frames,market)
          and record['source_availability_digests']==_availability_digests(frames,market,c),
          'CURRENT_EVENT_FRESH_SOURCE_BYTES_MISMATCH')
    return market

def _scope_g(slot,p):
    req=p.request;f=req.frame;z=req.zone.zone;a=req.obstacles
    _need(req.path==slot.rule and req.synthetic_fixture is False and f.instrument_id==slot.instrument_id
          and f.snapshot_id==slot.snapshot_id and f.timeframe==slot.timeframe and req.frame.symbol==p.asset['symbol']
          and f.bars.equals(p.frames[slot.timeframe]) and z.zone_id==slot.zone_id and z.version==slot.zone_version
          and req.zone.proof_id==slot.zone_freeze_proof_id and a.signal_index==slot.signal_idx
          and _utc(a.as_of)==_utc(slot.cutoff) and z.frozen_idx==slot.signal_idx-1
          and _utc(f.bars.index[z.frozen_idx])==_utc(slot.prior_as_of)
          and type(req.zone.clock)is V2SnapshotClockEvidence and type(a.clock)is V2SnapshotClockEvidence
          and req.zone.clock.independently_registered_review_sha256==slot.prior_evidence_id
          and a.clock.independently_registered_review_sha256==slot.signal_evidence_id
          and dict(req.zone.clock.universe.root.prefix_digests)==dict(slot.prior_prefix_digests)
          and dict(a.clock.universe.root.prefix_digests)==dict(slot.signal_prefix_digests),
          'CURRENT_EVENT_G_EXACT_ZONE_SIGNAL_ARCHIVE_MISMATCH')

def _canonical(slot,strategy=None):
    return make_event(instrument=slot.instrument_id,timeframe=slot.timeframe,zone_id=slot.zone_id,strategy=strategy or slot.rule,
        direction=slot.direction,signal_time=slot.cutoff,frozen={},ttl=1,status='SIGNAL')['event_id']

def _g_current_plan(slot,result,asset,last,*,synthetic=False):
    from .g_adapter import GAdapterResult,decision_plan_from_g_event
    _need(type(result)is GAdapterResult and result.status=='COMPLETE' and result.attempted is True and set(result.events)=={slot.rule},
          'CURRENT_EVENT_ORIGINAL_G_ADAPTER_NOT_COMPLETE')
    g=result.events[slot.rule];r=result.evidence
    _need((g.path,g.direction,g.timeframe,g.zone_id,g.zone_version,g.signal_idx)==(slot.rule,slot.direction,slot.timeframe,slot.zone_id,slot.zone_version,slot.signal_idx)
          and _utc(g.signal_time)==_utc(slot.cutoff) and g.confirmation_idx is not None and type(g.last_status_idx)is int
          and 0<=last-g.confirmation_idx<6 and g.last_status_idx in (last,last+1)
          and 'PATH_UNKNOWN' not in g.flags and (r.get('last_complete_index')==last)
          and g.status in ('ELIGIBLE','WAIT_ENTRY'),'CURRENT_EVENT_G_NATIVE_ACTIVE_LIFECYCLE_MISMATCH')
    plan=decision_plan_from_g_event(g,evidence=r)
    _need(plan['status'] in ('CURRENT','ELIGIBLE') and plan['confirmed_age_bars']==last-g.confirmation_idx
          and plan['instrument_id']==slot.instrument_id and plan['snapshot_id']==slot.snapshot_id
          and plan['event_id']==g.event_id and plan['path_id']==slot.rule,
          'CURRENT_EVENT_G_ORIGINAL_PLAN_SCOPE_NOT_ACTIVE')
    j=verify_join_for_plan(plan,allow_synthetic=synthetic)
    _need(j.get('receipt_verified')is True and j.get('gate') in (True,False),'CURRENT_EVENT_ORIGINAL_RR_CLOCK_COST_UNVERIFIED')
    assessment=assess_plan({**asset,'snapshot_id':slot.snapshot_id},plan,allow_synthetic=synthetic)
    # The full original decision remains separate; no RR-only eligibility.
    _need(assessment.get('eligible') in (True,False),'CURRENT_EVENT_ORIGINAL_FULL_ASSESSMENT_UNKNOWN')
    return g,assessment

def _gr_binding(slot,event,g,last_close,last):
    _need(event.get('event_id')==_canonical(slot) and event.get('strategy')==slot.rule and event.get('status')=='ELIGIBLE'
          and event.get('version')==1 and event.get('actual_fill') is None and event.get('actual_pnl') is None
          and event.get('confirmed_age')==last-g.confirmation_idx and 0<event['confirmed_age']<6
          and _utc(event.get('last_bar_time'))==_utc(last_close)
          and event['frozen'].get('runtime_event_id')==g.event_id and event['frozen'].get('slot_id')==slot.slot_id
          and event['frozen'].get('zone_version')==slot.zone_version and event['frozen'].get('stop')==g.stop
          and event['frozen'].get('target')==g.target and event['frozen'].get('target_obstacle')==g.target_obstacle,
          'CURRENT_EVENT_G_REVERSE_LIFECYCLE_ID_OR_EXPIRY_MISMATCH')

def map_actual_gr_candidate(slot,prepared,*,frames,asset,cutoff,freshness_evidence,prior_clock,signal_clock,confirmation_clocks,prepared_requests):
    """Current G1/G2 clean confirmed window; no invented earlier lifecycle seed."""
    try:
        c,f=_scope(slot,prepared,asset,frames,cutoff);_scope_g(slot,prepared)
        _need(slot.method=='G' and slot.rule in ('G1','G2') and type(prepared_requests)is tuple and prepared_requests
              and prepared_requests[-1] is prepared,'CURRENT_EVENT_G_REVERSE_CURRENT_REQUEST_NOT_FINAL_STEP')
        from .historical_lifecycle_v2 import verify_actual_gr_clean_confirmed_window
        _fresh(prepared,frames,slot,c,freshness_evidence)
        h=verify_actual_gr_clean_confirmed_window(slot,frames,prior_clock,signal_clock,confirmation_clocks=confirmation_clocks,
                                                prepared_requests=prepared_requests)
        _need(h.get('status')=='CONFIRMED_CLEAN_WINDOW_COMPONENT_VERIFIED' and h.get('actual_source_verified')is True,
              'CURRENT_EVENT_G_REVERSE_ACTUAL_LIFECYCLE_UNVERIFIED')
        dispatched=PreparedRequest.dispatch(prepared)
        _need(dispatched.get('status')=='ACTUAL_KERNEL_RUN' and dispatched.get('source_authority_verified')is True,
              'CURRENT_EVENT_ACTUAL_G_V2_KERNEL_UNVERIFIED')
        g,assess=_g_current_plan(slot,dispatched['kernel_result'],asset,len(f)-1)
        _gr_binding(slot,h['event'],g,f.index[-1],len(f)-1)
        from .runner import GCandidate
        return _out('CURRENT_EVENT_BINDING_ONLY_NOT_INVENTORY',status='ACTUAL_CURRENT_G_CANDIDATE_MAPPED',
                   candidate=GCandidate(h['event']['event_id'],prepared.request),actual_current_event_verified=True,
                   canonical_event_id=h['event']['event_id'],native_event_id=g.event_id,assessment_eligible=assess['eligible'])
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,OSError,sqlite3.Error) as ex:
        return _out(str(ex) if type(ex)is ValueError and str(ex).isascii() and str(ex).replace('_','').isalnum() else 'CURRENT_EVENT_G_REVERSE_CONTRACT_REJECTED')

def _gb_binding(slot,phase,g,born,last):
    birth=phase['canonical_birth_v1']
    _need(phase.get('status') in ('CONFIRMED','WAIT_ENTRY') and phase.get('phase')=='POST_CONFIRM_TRACKING'
          and phase.get('last_processed_index')==last and phase.get('confirmation_index') is not None
          and 0<=phase.get('confirmed_age',6)<6 and birth.get('event_id')==_canonical(slot)
          and birth.get('actual_fill') is None and birth.get('actual_pnl') is None,
          'CURRENT_EVENT_G_BREAKOUT_CURRENT_TECHNICAL_STATE_UNVERIFIED')
    _need(g.event_id==phase['original_event_id'] and g.breakout_idx==phase['breakout_index']
          and g.confirmation_idx==phase['confirmation_index'] and g.stop==birth['frozen']['stop']
          and g.target==birth['frozen']['target'] and g.target_obstacle==born.target_obstacle
          and g.target_geometry==born.target_geometry,'CURRENT_EVENT_G_BREAKOUT_ORIGINAL_B_C_FROZEN_GEOMETRY_MISMATCH')

def map_actual_gb_candidate(slot,prepared,*,frames,asset,cutoff,freshness_evidence,phase_clocks):
    """Current G3/G4 original B/C clocks + exact full typed execution tape."""
    try:
        c,f=_scope(slot,prepared,asset,frames,cutoff);_scope_g(slot,prepared)
        _need(slot.method=='G' and slot.rule in ('G3','G4'),'CURRENT_EVENT_G_BREAKOUT_SLOT_REQUIRED')
        _fresh(prepared,frames,slot,c,freshness_evidence)
        from .gb_actual_phase_v2 import project_actual_gb
        h=project_actual_gb(slot,frames,phase_clocks,latest_decision_at=c)
        _need(h.get('status')=='ACTUAL_TECHNICAL_PHASE' and h.get('actual_clock_binding_verified')is True,
              'CURRENT_EVENT_G_BREAKOUT_ACTUAL_PHASE_UNVERIFIED')
        phase=h['phase_projection'];birth=phase['canonical_birth_v1'];last=len(f)-1
        _need(phase.get('confirmation_index') is not None,'CURRENT_EVENT_G_BREAKOUT_C_CLOCK_MISSING')
        q=prepared.request.quote;cc=phase_clocks.get(f.index[phase['confirmation_index']].isoformat())
        from .historical_lifecycle_v2 import _clock_identity
        _need(type(cc)is V2SnapshotClockEvidence and type(q.confirmation_clock)is V2SnapshotClockEvidence
              and _clock_identity(cc)==_clock_identity(q.confirmation_clock),'CURRENT_EVENT_G_BREAKOUT_C_CLOCK_MISMATCH')
        dispatched=PreparedRequest.dispatch(prepared)
        _need(dispatched.get('status')=='ACTUAL_KERNEL_RUN' and dispatched.get('source_authority_verified')is True,
              'CURRENT_EVENT_ACTUAL_G_V2_KERNEL_UNVERIFIED')
        r=dispatched['kernel_result'];g,assess=_g_current_plan(slot,r,asset,last)
        typed=r.evidence.get('typed_execution_archive') or {}
        from src.production.g import replay_g
        req=prepared.request
        born=replay_g(f.iloc[:slot.signal_idx+1],req.zone.zone,req.obstacles.obstacles,
                instrument=asset['symbol'],timeframe=slot.timeframe,tick_size=req.tick_size,
                obstacles_complete=True,history_complete=True)[slot.rule]
        _need(typed.get('typed_full_quote_path_sha256') and typed.get('quote_source_reference_sha256') and typed.get('cost_source_reference_sha256'),
              'CURRENT_EVENT_G_BREAKOUT_ORIGINAL_TYPED_QUOTE_COST_MISSING')
        _gb_binding(slot,phase,g,born,last)
        from .runner import GCandidate
        return _out('CURRENT_EVENT_BINDING_ONLY_NOT_INVENTORY',status='ACTUAL_CURRENT_G_CANDIDATE_MAPPED',
                   candidate=GCandidate(birth['event_id'],prepared.request),actual_current_event_verified=True,
                   canonical_event_id=birth['event_id'],native_event_id=g.event_id,assessment_eligible=assess['eligible'])
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,OSError,sqlite3.Error) as ex:
        return _out(str(ex) if type(ex)is ValueError and str(ex).isascii() and str(ex).replace('_','').isalnum() else 'CURRENT_EVENT_G_BREAKOUT_CONTRACT_REJECTED')

def _pa_active_paths(plans,born,path_requests):
    active={p['path_id']:p for p in plans if p.get('status') in ('CURRENT','ELIGIBLE')}
    _need(bool(active) and set(active)<=set(born) and set(path_requests)==set(active)
          and all(p.get('status') in ('CURRENT','ELIGIBLE','WAIT_ENTRY','INVALID','MISSED','EXPIRED','COMPLETED','NOT_APPLICABLE') for p in plans),
          'CURRENT_EVENT_PA_ACTIVE_OR_UNRESOLVED_SIBLING_NOT_MAPPED')
    return active

def _pa_e1_binding(slot,pending,replay,plan,rd,last_close,last_decision,last,*,synthetic=False):
    # E1 has no invented lifecycle fill at signal. The dedicated original
    # first-quote technical bridge binds a child only after that quote.
    obs=replay.get('observations') or [];ref=replay.get('first_reference') or {}
    receipt=plan.get('pa_execution_clock_evidence') or {}
    lane='SYNTHETIC_ONLY' if synthetic else 'ACTUAL_REVIEW_ONLY'
    clock_lane='SYNTHETIC_ONLY' if synthetic else 'ACTUAL_SOURCE_ADAPTER_ONLY'
    age=last-slot.signal_idx
    _need(type(pending)is dict and pending.get('entry') is None
          and pending.get('entry_rule')=='NEXT_AVAILABLE_ACTUAL_QUOTE_AFTER_SIGNAL'
          and pending.get('zone_version')==slot.zone_version and pending.get('zone_freeze_proof_id')==slot.zone_freeze_proof_id
          and pending.get('signal_engine_event_id')==rd['event_id']
          and pending.get('canonical_pa_signal_event_id')==_canonical(slot,'PA')
          and (pending['stop'],pending['target'])==(plan['stop'],plan['target'])
          and pending['first_obstacle']==rd.get('evidence',{}).get('path_obstacles',{}).get('E1')
          and plan['first_obstacle_id']==pending['first_obstacle']['obstacle_id'],
          'CURRENT_EVENT_PA_E1_ORIGINAL_FROZEN_GEOMETRY_MISMATCH')
    _need(replay.get('status')=='PARTIAL_E1_OBSERVATION_RECOMPUTED' and replay.get('lane')==lane
          and replay.get('technical_state')=='CURRENT' and replay.get('terminal_or_censored') is False
          and replay.get('original_sixth_bar_processed') is False and 0<=age<6
          and replay.get('actual_fill') is None and replay.get('actual_pnl') is None
          and replay.get('actual_entry_execution_claimed') is False
          and replay.get('observed_quote_clock_verified') is (not synthetic)
          and replay.get('frozen_e1_geometry')==pending
          and replay.get('canonical_pa_signal_event_id')==_canonical(slot,'PA')
          and replay.get('canonical_e1_child_id')==_canonical(slot,'PA_E1')
          and bool(obs) and obs[-1].get('technical_state')=='CURRENT'
          and obs[-1].get('signal_age_completed_bars')==age and obs[-1].get('history_freshness') is None
          and _utc(obs[-1].get('last_complete_bar'))==_utc(last_close)
          and _utc(obs[-1].get('decision_at'))==_utc(last_decision)
          and obs[-1].get('adapter_path_event_id')==plan['event_id']==rd['event_id']+'|E1',
          'CURRENT_EVENT_PA_E1_ORIGINAL_CURRENT_LIFECYCLE_UNVERIFIED')
    _need(receipt.get('lane')==clock_lane and (synthetic or receipt.get('actual_clock_verified')is True)
          and isinstance(receipt.get('receipt_sha256'),str)
          and obs[-1].get('entry_clock_receipt_sha256')==receipt['receipt_sha256']
          and obs[-1].get('first_reference')==ref and ref.get('actual_fill') is None
          and ref.get('price')==plan.get('planned_entry') and _utc(ref.get('observed_at'))==_utc((receipt.get('clock_times')or{}).get('reference_at')),
          'CURRENT_EVENT_PA_E1_FIRST_EXECUTABLE_QUOTE_OR_RECEIPT_MISMATCH')

def map_actual_pa_candidate(slot,prepared,*,frames,asset,cutoff,freshness_evidence,path_requests):
    """Narrow PA signal-level mapping, not a single qualifying RR path.

    path_requests maps each current executable E1..E7 path to actual separately
    prepared decisions, ending at the exact current request. E1 uses its own
    first-quote bridge; E2..E7 require contiguous closed decisions. Missing
    current or unresolved siblings cannot be fabricated into lifecycle proof.
    Original E8 observations remain nonranking; only E1..7 formal paths
    belong to the original PACandidate. Historical path state is recomputed,
    not passed in as an accepted receipt.
    """
    try:
        c,f=_scope(slot,prepared,asset,frames,cutoff)
        _need(slot.method=='PA' and slot.rule in ('PINBAR','ENGULFING')
              and prepared.signal_idx==slot.signal_idx and prepared.direction==slot.direction
              and isinstance(path_requests,Mapping),'CURRENT_EVENT_PA_EXACT_SIGNAL_REQUIRED')
        market=_fresh(prepared,frames,slot,c,freshness_evidence)
        from .pa_inventory_v2_component import _paired,_exact_source
        from .pa_historical_lifecycle import birth_pa_paths,replay_pa_closes,PAClosedStep
        from .pa_e1_lifecycle import PAE1Decision,replay_pa_e1
        _need(_exact_source(prepared,frames,slot,_utc(f.index[-1])),'CURRENT_EVENT_PA_CURRENT_SOURCE_SCOPE_MISMATCH')
        h=_paired(prepared,slot,c);known=_utc(h.signal_clock.decision_at)
        b=birth_pa_paths(frames,asset,slot,prepared.context,h,known_at=known)
        pending=b.get('pending_e1')
        _need((b.get('status')=='PARTIAL_TECHNICAL_PATH_BIRTHS' or
              (b.get('status')=='NOT_RUN' and type(pending)is dict and b.get('signal_state')=='TRUE'))
              and b.get('lane')=='ACTUAL_REVIEW_ONLY' and b.get('canonical_pa_signal_event_id')==_canonical(slot,'PA'),
              'CURRENT_EVENT_PA_ORIGINAL_BIRTH_UNVERIFIED')
        born={e['frozen']['path_id']:e for e in b['births']}
        # A pending E1 geometry is not a technical birth. It only permits
        # the separate actual first-quote replay below.
        if type(pending)is dict:born['E1']=pending
        dispatch=PreparedRequest.dispatch(prepared)
        _need(dispatch.get('status')=='ACTUAL_KERNEL_RUN' and dispatch.get('source_authority_verified')is True,
              'CURRENT_EVENT_ACTUAL_PA_V2_KERNEL_UNVERIFIED')
        result=dispatch['kernel_result'];rd=result.get('result') or {};plans=result.get('plans') or []
        _need(result.get('status')=='RUN' and result.get('candidate_evaluated')is True
              and rd.get('signal_idx')==slot.signal_idx and rd.get('direction')==slot.direction
              and rd.get('timeframe')==slot.timeframe and rd.get('pattern')==slot.rule
              and _utc(rd.get('signal_time'))==_utc(slot.cutoff) and len(f)-1-slot.signal_idx<6
              and len(plans)==8 and set(p['path_id'] for p in plans)=={'E1','E2','E3_BODY','E3_RANGE','E4','E5','E6','E7'},
              'CURRENT_EVENT_PA_FULL_ORIGINAL_ADAPTER_UNVERIFIED')
        active=_pa_active_paths(plans,born,path_requests)
        decisions={}
        for name,p in active.items():
            steps=path_requests[name];original=born[name];e1=name=='E1';freeze=original if e1 else original['frozen']
            _need(type(steps)is tuple and bool(steps) and steps[-1] is prepared
                  and freeze['signal_engine_event_id']==rd['event_id'] and p['event_id']==rd['event_id']+'|'+name
                  and (p['zone_id'],p['zone_version'],p['stop'],p['target'])==
                      (slot.zone_id,slot.zone_version,freeze['stop'],freeze['target'])
                  and (e1 or p['planned_entry']==freeze['entry']),
                  'CURRENT_EVENT_PA_EXACT_CURRENT_PATH_OR_FROZEN_GEOMETRY_MISMATCH')
            verified_steps=[]
            for q in steps:
                _need(type(q)is PreparedRequest and q.synthetic is False and q.strategy=='PA','CURRENT_EVENT_PA_TYPED_CLOSE_REQUEST_REQUIRED')
                end=_utc(q.frames[slot.timeframe].index[-1]);at=_utc(q.as_of)
                _need(end is not None and at is not None and (end>=_utc(slot.cutoff) if e1 else end>_utc(slot.cutoff))
                      and end<=at<=c and at>known and _exact_source(q,frames,slot,end),'CURRENT_EVENT_PA_CLOSE_SOURCE_SCOPE_MISMATCH')
                qh=_paired(q,slot,at)
                from .historical_lifecycle_v2 import _clock_identity
                _need(_clock_identity(qh.prior_clock)==_clock_identity(h.prior_clock)
                      and _clock_identity(qh.signal_clock)==_clock_identity(h.signal_clock),
                      'CURRENT_EVENT_PA_HISTORICAL_CLOCK_REPLACED')
                _actual_current_source(q.universe.root,q.frames,q.db_path,q.current_source_snapshot_id,end,at,q.native_calendar)
                # Native source admission verified exact expected calendar and
                # complete raw rows. Only now make internal original typed
                # calendar, not provided caller pass flags.
                bars=q.frames[slot.timeframe]
                src=tuple(set(bars.source_id))
                _need(len(src)==1,'CURRENT_EVENT_PA_CLOSE_SOURCE_ID_AMBIGUOUS')
                cal=VerifiedCalendar(slot.instrument_id,slot.timeframe,end,tuple(bars.index),
                    historical_prefix_digests(q.frames,end)[slot.timeframe],src[0],True,True,True)
                if e1:verified_steps.append(PAE1Decision(q.frames,at,q.context,q.quote_archive,q.timed_cost,cal))
                else:verified_steps.append(PAClosedStep(q.frames,cal,at,q.context,q.quote_archive,q.timed_cost))
            if e1:
                replay=replay_pa_e1(frames,asset,slot,prepared.context,h,tuple(verified_steps),known_at=known)
                _pa_e1_binding(slot,pending,replay,p,rd,f.index[-1],c,len(f)-1)
            else:
                replay=replay_pa_closes(frames,asset,slot,prepared.context,h,tuple(verified_steps),path_id=name,known_at=known)
                ev=replay.get('event') or {}
                _need(replay.get('status')=='TECHNICAL_TRANSITION_BOUND' and replay.get('lane')=='ACTUAL_REVIEW_ONLY'
                      and ev.get('event_id')==original['event_id']==_canonical(slot,'PA_'+name) and ev.get('status')=='ELIGIBLE'
                      and ev.get('version')==1 and ev.get('actual_fill') is None and ev.get('actual_pnl') is None
                      and _utc(ev.get('last_bar_time'))==_utc(f.index[-1]) and ev.get('confirmed_age',6)<6
                      and ev.get('frozen')==freeze,'CURRENT_EVENT_PA_ORIGINAL_CURRENT_LIFECYCLE_UNVERIFIED')
            join=verify_join_for_plan(p)
            _need(join.get('receipt_verified')is True and join.get('gate') in (True,False),
                  'CURRENT_EVENT_PA_ORIGINAL_RR_CLOCK_COST_UNVERIFIED')
            decision=assess_plan({**asset,'snapshot_id':slot.snapshot_id},p)
            _need(decision.get('eligible') in (True,False),'CURRENT_EVENT_PA_ORIGINAL_FULL_ASSESSMENT_UNKNOWN')
            decisions[name]=decision['eligible']
        from .runner import PACandidate
        return _out('CURRENT_EVENT_BINDING_ONLY_NOT_INVENTORY',status='ACTUAL_CURRENT_PA_CANDIDATE_MAPPED',
            candidate=PACandidate(b['canonical_pa_signal_event_id'],slot.signal_idx,slot.direction,prepared.context,h,slot.rule,
                                 quote_archive=prepared.quote_archive,timed_cost=prepared.timed_cost,market_as_of=market),
            actual_current_event_verified=True,canonical_event_id=b['canonical_pa_signal_event_id'],
            assessment_eligible=decisions)
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,OSError,sqlite3.Error) as ex:
        return _out(str(ex) if type(ex)is ValueError and str(ex).isascii() and str(ex).replace('_','').isalnum() else 'CURRENT_EVENT_PA_CONTRACT_REJECTED')
