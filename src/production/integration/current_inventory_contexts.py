"""Independent V2 technical slot coverage before any current A inventory.

No detached result JSON, caller-complete booleans, or partial path-list can
become a CandidateInventory. Every historical demand is reconstructed from
the independently pinned V2 source/registry/calendar clocks, then evaluated
on the original typed PA/G code. Initial complete active seed is separate;
the repository still cannot admit an actual complete older V2 inventory.
"""
from dataclasses import dataclass,field,asdict
from collections.abc import Mapping
import sqlite3
import pandas as pd
from .historical_inventory import CandidateSlot,_digest,_iso,_utc
from .historical_inventory_v2 import enumerate_actual_v2_requirements,rehearse_v2_requirements
from .formal_v2_transport import PreparedRequest
from .formal_v2_clock import V2SnapshotClockEvidence,verify_actual_clock
from .current_event_candidate_v2 import map_actual_gr_candidate,map_actual_gb_candidate,map_actual_pa_candidate
from src.production.lifecycle import TERMINAL

@dataclass(frozen=True)
class V2SlotReplayInput:
    """Actual typed replay inputs for one slot, never an asserted outcome."""
    slot_id:str
    prepared:PreparedRequest|None=None
    prepared_requests:tuple=()
    freshness_evidence:object|None=None
    pa_path_requests:Mapping=field(default_factory=dict)
    pa_component:object|None=None

def _need(ok,reason):
    if not ok:raise ValueError(reason)

def _row(slot,kind,reason,*,event_id=None,candidate=None,last_bar=None):
    return {'slot_id':slot.slot_id,'kind':kind,'reason':reason,'canonical_event_id':event_id,
            'candidate':candidate,'last_bar':None if last_bar is None else _iso(last_bar)}

def _unknown(slot,reason):return _row(slot,'UNKNOWN',reason)

def _clean_reason(v):
    return v if isinstance(v,str) and len(v)<=160 and v.isascii() and v.replace('_','').isalnum() else 'TYPED_SLOT_INPUT_OR_SOURCE_UNVERIFIED'

def _prefix(frames,end):return {k:f.loc[f.index<=end] for k,f in frames.items()}

def _clocks_for(slot,frames,clocks,start,end):
    return tuple(clocks[(slot.timeframe,_iso(t))] for t in frames[slot.timeframe].index[start:end+1])

def _ground_slot(slot,frames,clocks):
    pc,sc=clocks[(slot.timeframe,slot.prior_as_of)],clocks[(slot.timeframe,slot.cutoff)]
    _need(type(pc)is V2SnapshotClockEvidence and type(sc)is V2SnapshotClockEvidence,'V2_SLOT_ORIGINAL_TYPED_CLOCK_REQUIRED')
    return pc,sc

def _candidate_row(slot,r,last):
    from .runner import PACandidate,GCandidate
    _need(r.get('actual_current_event_verified') is True and type(r.get('candidate'))is (PACandidate if slot.method=='PA' else GCandidate)
          and r['candidate'].candidate_id==r.get('canonical_event_id'),'V2_SLOT_CURRENT_TYPED_CANDIDATE_UNVERIFIED')
    return _row(slot,'CURRENT','ORIGINAL_CURRENT_TYPED_EVENT_MAPPED',event_id=r['canonical_event_id'],candidate=r['candidate'],last_bar=last)

def _actual_gr(slot,frames,asset,c,clocks,item):
    from .historical_lifecycle_v2 import derive_actual_g_reversal,verify_actual_gr_clean_confirmed_window
    pc,sc=_ground_slot(slot,frames,clocks);f=frames[slot.timeframe];i=slot.signal_idx;last=len(f)-1
    from .gb_actual_phase_v2 import _source_tick
    source_asset,tick=_source_tick(sc,slot,frames,f.index[i],_utc(sc.decision_at))
    _need(type(tick) in (int,float) and tick>0 and source_asset.get('tick_size')==asset.get('tick_size')==tick
          and all(abs(float(v)/tick-round(float(v)/tick))<=1e-7 for v in f.iloc[:i+1][['open','high','low','close']].to_numpy().ravel()),
          'V2_SLOT_GR_ACTUAL_TICK_GRID_UNVERIFIED')
    birth=derive_actual_g_reversal(slot,frames,pc,sc)
    if birth.get('status')=='NO_BIRTH_TECHNICALLY_VERIFIED' and birth.get('actual_source_verified')is True:
        return _row(slot,'NO_BIRTH','ORIGINAL_GR_NO_BIRTH_VERIFIED',last_bar=f.index[i])
    if birth.get('status')!='TECHNICAL_BIRTH_DERIVED' or birth.get('actual_source_verified') is not True:
        return _unknown(slot,_clean_reason(birth.get('reason')))
    if last==i:return _row(slot,'PENDING','ORIGINAL_GR_WAIT_CONFIRM_AT_LATEST_CLOSE',event_id=birth['event']['event_id'],last_bar=f.index[i])
    # Original confirmation window stops at earliest confirmed/terminal.
    # Supply causal clocks only through the attempted completed prefix.
    conf=None;used=()
    for n in range(1,min(3,last-i)+1):
        used=_clocks_for(slot,frames,clocks,i+1,i+n)
        conf=derive_actual_g_reversal(slot,_prefix(frames,f.index[i+n]),pc,sc,transition_clocks=used)
        if conf.get('actual_source_verified')is not True:return _unknown(slot,_clean_reason(conf.get('reason')))
        if conf.get('event',{}).get('status')!='WAIT_CONFIRM':break
    ev=conf.get('event') or {};state=ev.get('status')
    if state in TERMINAL:return _row(slot,'TERMINAL','ORIGINAL_GR_PRECONFIRM_TERMINAL',event_id=ev['event_id'],last_bar=ev['last_bar_time'])
    if state=='WAIT_CONFIRM' and _utc(ev.get('last_bar_time'))==_utc(f.index[-1]):
        return _row(slot,'PENDING','ORIGINAL_GR_WAIT_CONFIRM_AT_LATEST_CLOSE',event_id=ev['event_id'],last_bar=ev['last_bar_time'])
    if state!='CONFIRMED':return _unknown(slot,'V2_SLOT_GR_CONFIRMATION_OR_ORDER_UNKNOWN')
    ci=i+len(used);end=min(last,ci+6);requests=item.prepared_requests if item is not None else ()
    if not requests or len(requests)>end-ci:return _unknown(slot,'V2_SLOT_GR_COMPLETE_TYPED_POSTCONFIRM_WINDOW_MISSING')
    through=ci+len(requests)
    clean=verify_actual_gr_clean_confirmed_window(slot,_prefix(frames,f.index[through]),pc,sc,confirmation_clocks=used,
        prepared_requests=requests,allow_verified_terminal=True,postconfirmation_clocks=_clocks_for(slot,frames,clocks,ci+1,through))
    if clean.get('status') not in ('CONFIRMED_CLEAN_WINDOW_COMPONENT_VERIFIED','CONFIRMED_TERMINAL_WINDOW_COMPONENT_VERIFIED') or clean.get('actual_source_verified')is not True:
        return _unknown(slot,_clean_reason(clean.get('reason')))
    ev=clean['event']
    if ev.get('status') in TERMINAL:
        why='ORIGINAL_GR_VERIFIED_CLOSED_FIRST_QUOTE_TERMINAL' if clean['status']=='CONFIRMED_TERMINAL_WINDOW_COMPONENT_VERIFIED' else 'ORIGINAL_GR_VERIFIED_SIXTH_CLOSE'
        return _row(slot,'TERMINAL',why,event_id=ev['event_id'],last_bar=ev['last_bar_time'])
    if through!=end:return _unknown(slot,'V2_SLOT_GR_COMPLETE_TYPED_POSTCONFIRM_WINDOW_MISSING')
    if end!=last or item.prepared is None:return _unknown(slot,'V2_SLOT_GR_CURRENT_SOURCE_OR_REQUEST_MISSING')
    r=map_actual_gr_candidate(slot,item.prepared,frames=frames,asset=asset,cutoff=c,freshness_evidence=item.freshness_evidence,
                              prior_clock=pc,signal_clock=sc,confirmation_clocks=used,prepared_requests=requests)
    return _candidate_row(slot,r,f.index[-1]) if r.get('actual_current_event_verified')is True else _unknown(slot,_clean_reason(r.get('reason')))

def _actual_gb(slot,frames,asset,c,clocks,item):
    from .gb_actual_phase_v2 import project_actual_gb
    from .gb_confirmed_quote_v2 import verify_actual_gb_clean_confirmed_window
    f=frames[slot.timeframe];i=slot.signal_idx;last=len(f)-1;pc,sc=_ground_slot(slot,frames,clocks)
    born_clocks={slot.prior_as_of:pc,slot.cutoff:sc}
    birth=project_actual_gb(slot,_prefix(frames,f.index[i]),born_clocks,latest_decision_at=sc.decision_at)
    if birth.get('status')=='NO_BIRTH_TECHNICALLY_VERIFIED' and birth.get('actual_clock_binding_verified')is True and birth.get('technical_no_birth')is True:
        return _row(slot,'NO_BIRTH','ORIGINAL_GB_NO_BIRTH_VERIFIED',last_bar=f.index[i])
    if birth.get('status')!='ACTUAL_TECHNICAL_PHASE' or birth.get('actual_clock_binding_verified')is not True:
        return _unknown(slot,_clean_reason(birth.get('reason')))
    phase_end=min(last,i+12)
    all_clocks={_iso(t):clocks[(slot.timeframe,_iso(t))] for t in f.index[i-1:phase_end+1]}
    phase=project_actual_gb(slot,_prefix(frames,f.index[phase_end]),all_clocks,latest_decision_at=c)
    if phase.get('status')!='ACTUAL_TECHNICAL_PHASE' or phase.get('actual_clock_binding_verified')is not True:
        return _unknown(slot,_clean_reason(phase.get('reason')))
    ph=phase['phase_projection'];eid=ph['canonical_birth_v1']['event_id'];ci=ph.get('confirmation_index')
    if ci is None:
        if ph['status'] in TERMINAL:return _row(slot,'TERMINAL','ORIGINAL_GB_PRE_RETEST_TERMINAL',event_id=eid,last_bar=f.index[ph['last_processed_index']])
        if ph['status']=='WAIT_RETEST' and ph['last_processed_index']==last:
            return _row(slot,'PENDING','ORIGINAL_GB_WAIT_RETEST_AT_LATEST_CLOSE',event_id=eid,last_bar=f.index[-1])
        return _unknown(slot,'V2_SLOT_GB_RETEST_OR_ORDER_UNKNOWN')
    end=min(last,ci+6);requests=item.prepared_requests if item is not None else ()
    if end>ci:
        if not requests or len(requests)>end-ci:return _unknown(slot,'V2_SLOT_GB_COMPLETE_TYPED_POSTCONFIRM_WINDOW_MISSING')
        through=ci+len(requests)
        closed_clocks={_iso(t):clocks[(slot.timeframe,_iso(t))] for t in f.index[i-1:through+1]}
        clean=verify_actual_gb_clean_confirmed_window(slot,_prefix(frames,f.index[through]),closed_clocks,
            prepared_requests=requests,latest_decision_at=c,allow_verified_terminal=True)
        if clean.get('status') not in ('ACTUAL_CLEAN_GB_WINDOW_COMPONENT','ACTUAL_TERMINAL_GB_WINDOW_COMPONENT') or clean.get('actual_source_verified')is not True:
            return _unknown(slot,_clean_reason(clean.get('reason')))
        if clean.get('original_status') in TERMINAL:
            why='ORIGINAL_GB_VERIFIED_CLOSED_FIRST_QUOTE_TERMINAL' if clean['status']=='ACTUAL_TERMINAL_GB_WINDOW_COMPONENT' else 'ORIGINAL_GB_VERIFIED_SIXTH_CLOSE'
            return _row(slot,'TERMINAL',why,event_id=eid,last_bar=clean['closed_bar_receipts'][-1]['closed_bar_at'])
        if through!=end:return _unknown(slot,'V2_SLOT_GB_COMPLETE_TYPED_POSTCONFIRM_WINDOW_MISSING')
    if end!=last or item is None or item.prepared is None:
        return _unknown(slot,'V2_SLOT_GB_CURRENT_SOURCE_OR_REQUEST_MISSING')
    r=map_actual_gb_candidate(slot,item.prepared,frames=frames,asset=asset,cutoff=c,freshness_evidence=item.freshness_evidence,phase_clocks=all_clocks)
    return _candidate_row(slot,r,f.index[-1]) if r.get('actual_current_event_verified')is True else _unknown(slot,_clean_reason(r.get('reason')))

def _no_zone_pa(slot,frames,asset,clocks):
    """Complete verified no-role prior catalogue; original PA A is false."""
    from src.production.pa import PAContext,evaluate_pa
    from .historical_inventory_v2 import _snapshot_catalog
    pc,sc=_ground_slot(slot,frames,clocks);f=frames[slot.timeframe]
    p=verify_actual_clock(pc,frames,snapshot_id=slot.snapshot_id,instrument_id=slot.instrument_id,timeframe=slot.timeframe,
          market_as_of=slot.prior_as_of,latest_decision_at=f.iloc[slot.pattern_start_idx]['bar_start'])
    s=verify_actual_clock(sc,frames,snapshot_id=slot.snapshot_id,instrument_id=slot.instrument_id,timeframe=slot.timeframe,
          market_as_of=slot.cutoff,latest_decision_at=sc.decision_at)
    _need(p is not None and s is not None,'V2_SLOT_PA_NO_ZONE_ACTUAL_CLOCK_UNVERIFIED')
    catalog=_snapshot_catalog(p,rules_hash=slot.rules_hash,synthetic=False)
    role='support' if slot.direction=='long' else 'resistance'
    _need(not any(z.zone.kind==role for z in catalog.zones),'V2_SLOT_PA_NO_ZONE_CONTRADICTS_ACTUAL_CATALOG')
    r=evaluate_pa(f.iloc[:slot.signal_idx+1],slot.direction,slot.signal_idx,None,s.obstacles,
        PAContext(asset['symbol'],slot.timeframe,zone_set_verified=True,obstacles_verified=True,analysis_cutoff=sc.decision_at),
        cutoff_idx=slot.signal_idx,pattern_name=slot.rule)
    _need(r.A_pass=='FALSE' and r.PA_Signal=='FALSE','V2_SLOT_PA_NO_ZONE_ORIGINAL_NEGATIVE_UNVERIFIED')
    return _row(slot,'NO_BIRTH','ORIGINAL_PA_COMPLETE_NO_ZONE_NEGATIVE',last_bar=slot.cutoff)

def _actual_pa(slot,frames,asset,c,clocks,item):
    if slot.zone_id is None:return _no_zone_pa(slot,frames,asset,clocks)
    if item is None or item.pa_component is None:
        return _unknown(slot,'V2_SLOT_PA_INDEPENDENT_TYPED_BIRTH_TRANSITION_INPUT_MISSING')
    from .pa_inventory_v2_component import PAInventoryV2ComponentInput,recompute_pa_v2_inventory_component
    _need(type(item.pa_component)is PAInventoryV2ComponentInput,'V2_SLOT_PA_INDEPENDENT_COMPONENT_INPUT_REQUIRED')
    result=recompute_pa_v2_inventory_component(frames,asset,slot,item.pa_component,cutoff=c,rules_hash=slot.rules_hash)
    if result.get('status')=='V2_PA_TECHNICAL_NEGATIVE_SLOT_RECOMPUTED' and result.get('signal_state')=='FALSE':
        return _row(slot,'NO_BIRTH','ORIGINAL_PA_NEGATIVE_SLOT_VERIFIED',last_bar=slot.cutoff)
    return _resolved_pa_slot(slot,result,frames,asset,c,item)

def _resolved_pa_slot(slot,result,frames,asset,c,item,*,synthetic=False):
    """Consume only the exact all-eight result of the just-executed bridge."""
    from .pa_historical_lifecycle import _hash
    from .pa_slot_resolution import PATHS
    want='PA_TECHNICAL_SLOT_ALL_EIGHT_RESOLVED' if synthetic else 'V2_PA_TECHNICAL_SLOT_ALL_EIGHT_RESOLVED'
    coverage=result if synthetic else result.get('technical_slot_resolution') or {}
    lane='SYNTHETIC_ONLY' if synthetic else 'ACTUAL_REVIEW_ONLY'
    if (result.get('status')!=want or coverage.get('status')!='PA_TECHNICAL_SLOT_ALL_EIGHT_RESOLVED'
        or coverage.get('technical_slot_complete')is not True or coverage.get('lane')!=lane
        or coverage.get('slot_id')!=slot.slot_id
        or coverage.get('resolution_sha256')!=_hash({k:v for k,v in coverage.items() if k!='resolution_sha256'})):
        return _unknown(slot,'V2_SLOT_PA_ALL_EIGHT_ORIGINAL_PATHS_UNVERIFIED')
    states=coverage.get('paths') or {};eid=coverage.get('canonical_pa_signal_event_id')
    from .current_event_candidate_v2 import _canonical
    if set(states)!=PATHS or eid!=_canonical(slot,'PA'):
        return _unknown(slot,'V2_SLOT_PA_PARENT_OR_PATH_INVENTORY_MISMATCH')
    if any(v.get('state') not in TERMINAL|{'INAPPLICABLE','CURRENT','WAIT_ENTRY'} for v in states.values()):
        return _unknown(slot,'V2_SLOT_PA_UNRESOLVED_OR_SKIPPED_PATH_TRANSITION')
    for name,v in states.items():
        if v.get('state')=='INAPPLICABLE':continue
        # Only E1 awaiting the first independently proven post-signal quote
        # may lack a child canonical event, and that is not a current path.
        if v.get('event_id') is None and name=='E1' and v.get('state')=='WAIT_ENTRY':continue
        if v.get('event_id')!=_canonical(slot,'PA_'+name):
            return _unknown(slot,'V2_SLOT_PA_CHILD_CANONICAL_ID_MISMATCH')
    current={name for name,v in states.items() if v['state']=='CURRENT'}
    pending={name for name,v in states.items() if v['state']=='WAIT_ENTRY'}
    latest=frames[slot.timeframe].index[-1]
    if not current:
        if pending:return _row(slot,'PENDING','ORIGINAL_PA_ALL_EIGHT_RESOLVED_NO_CURRENT_EXECUTABLE',event_id=eid,last_bar=latest)
        actual_paths=result.get('technical_paths') or {}
        times=[_utc(v.get('last_bar_time')) for n,v in actual_paths.items() if n in states and states[n]['state'] in TERMINAL]
        return _row(slot,'TERMINAL','ORIGINAL_PA_ALL_EIGHT_RESOLVED_TERMINAL',event_id=eid,
                    last_bar=max((t for t in times if t is not None),default=_utc(slot.cutoff)))
    if synthetic:
        # Synthetic caller must use separate original typed current-candidate
        # rehearsal, never convert technical-only coverage into a candidate.
        return _unknown(slot,'SYNTHETIC_PA_CURRENT_TYPED_MAPPING_REQUIRED')
    if item is None or item.prepared is None:return _unknown(slot,'V2_SLOT_PA_CURRENT_PATH_CONTEXT_MISSING')
    r=map_actual_pa_candidate(slot,item.prepared,frames=frames,asset=asset,cutoff=c,freshness_evidence=item.freshness_evidence,
                              path_requests=item.pa_path_requests)
    if (r.get('actual_current_event_verified')is not True or r.get('canonical_event_id')!=eid
        or set(r.get('assessment_eligible') or {})!=current):
        return _unknown(slot,'V2_SLOT_PA_CURRENT_ALL_EIGHT_STATE_AND_TYPED_PATHS_MISMATCH')
    return _candidate_row(slot,r,latest)

def _aggregate(requirements,rows,*,synthetic):
    # Internal only: all rows are freshly executed by the lane's actual
    # typed evaluators or original synthetic fixture function below.
    ids=[s.slot_id for s in requirements['slots']];seen=[r['slot_id'] for r in rows]
    reasons=[]
    if len(ids)!=len(set(ids)) or len(seen)!=len(set(seen)) or set(ids)!=set(seen):reasons.append('V2_SLOT_INCOMPLETE_DUPLICATE_OR_EXTRA')
    events=[r['canonical_event_id'] for r in rows if r['canonical_event_id'] is not None]
    if len(events)!=len(set(events)):reasons.append('V2_SLOT_CANONICAL_EVENT_COLLISION_UNRESOLVED')
    unknown=[r for r in rows if r['kind']=='UNKNOWN']
    if unknown:reasons.append('V2_SLOT_UNKNOWN_OR_UNSUPPORTED_TRANSITIONS_REMAIN')
    if any(r['kind'] not in ('NO_BIRTH','TERMINAL','PENDING','CURRENT','UNKNOWN') for r in rows):reasons.append('V2_SLOT_OUTCOME_INVALID')
    # Nonempty seed coverage is not discharged by these local slot proofs.
    # Neither successful slot coverage nor a private persisted result may
    # substitute for a freshly independently rederived older V2 inventory.
    return {'requirement_scope':requirements['scope'],'required_slot_objects':tuple(requirements['slots']),
            'required_cutoffs':requirements['cutoffs'],
            'status':'SYNTHETIC_SLOT_COVERAGE_REHEARSED_ONLY' if synthetic and not reasons else
                     'ACTUAL_TECHNICAL_SLOT_COVERAGE_ONLY' if not reasons else 'PARTIAL_OR_UNKNOWN',
            'technical_slot_coverage_complete':not reasons,'actual_requirement_source_verified':not synthetic,
            'actual_source_verified':not synthetic and not reasons,
            'required_slots':len(ids),'executed_slots':len(rows),'known_slots':len(rows)-len(unknown),
            'no_birth_slots':sum(r['kind']=='NO_BIRTH' for r in rows),'terminal_slots':sum(r['kind']=='TERMINAL' for r in rows),
            'pending_slots':sum(r['kind']=='PENDING' for r in rows),'current_slots':sum(r['kind']=='CURRENT' for r in rows),
            'rows':rows,'reasons':reasons+['ACTUAL_COMPLETE_PRIOR_V2_ACTIVE_SEED_REDERIVATION_UNAVAILABLE'],
            'requirements_sha256':requirements['requirements_sha256'],'initial_active_seed_verified':False,
            'formal_exhaustive':False,'live_inventory_ready':False,'formal_A_board_complete':False,'M5':'LOCKED'}

def audit_actual_v2_slot_coverage(frames,asset,*,snapshot_id,cutoff,rules_hash,catalog_clocks,slot_inputs=()):
    """Re-run entire actual historical requirement scope and classify each slot.

    No input is needed for a recomputable technical negative; all current and
    later terminal events require exact original typed replay inputs.
    """
    req=enumerate_actual_v2_requirements(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules_hash,catalog_clocks=catalog_clocks)
    if req.get('requirements_verified')is not True:
        return {'status':'NOT_RUN','reason':'V2_ACTUAL_REQUIREMENTS_UNVERIFIED','details':req.get('reasons',[]),
                'actual_source_verified':False,'technical_slot_coverage_complete':False,'formal_exhaustive':False,
                'live_inventory_ready':False,'formal_A_board_complete':False,'M5':'LOCKED'}
    return _audit_recomputed_actual_requirements(req,frames,asset,cutoff,catalog_clocks,slot_inputs)

def _audit_recomputed_actual_requirements(req,frames,asset,cutoff,catalog_clocks,slot_inputs):
    # Private: both public actual sources rederive their requirement mapping
    # independently before entering the same original slot execution.
    c=_utc(cutoff);slots=req['slots'];by={};expected={s.slot_id for s in slots}
    if type(slot_inputs)is not tuple:
        return {**_aggregate(req,[],synthetic=False),'status':'NOT_RUN','technical_slot_coverage_complete':False,
                'reason':'V2_SLOT_INPUT_TYPED_TUPLE_REQUIRED'}
    for x in slot_inputs:
        if type(x)is not V2SlotReplayInput or x.slot_id in by or x.slot_id not in expected:
            return {**_aggregate(req,[],synthetic=False),'status':'NOT_RUN','technical_slot_coverage_complete':False,
                   'reason':'V2_SLOT_INPUT_DUPLICATE_EXTRA_OR_TYPE_MISMATCH'}
        by[x.slot_id]=x
    rows=[];prior_slots={};prior_rows={}
    from .g_old_inventory_slot import OLD_G_SEED_REASONS,audit_old_fixed_slot
    for s in slots:
        try:
            fn=_actual_pa if s.method=='PA' else _actual_gr if s.rule in ('G1','G2') else _actual_gb
            row=fn(s,frames,asset,c,catalog_clocks,by.get(s.slot_id))
            if s.method=='G' and row.get('kind')=='UNKNOWN' and row.get('reason') in OLD_G_SEED_REASONS:
                row=audit_old_fixed_slot(s,frames,asset,c,catalog_clocks,by.get(s.slot_id),
                        previous_slots=prior_slots,previous_rows=prior_rows)
            rows.append(row)
        except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,OSError,sqlite3.Error) as ex:
            rows.append(_unknown(s,_clean_reason(str(ex))))
        prior_slots[s.slot_id]=s;prior_rows[s.slot_id]=rows[-1]
    return _aggregate(req,rows,synthetic=False)

@dataclass(frozen=True)
class V2LocalCandidateSet:
    """Independently assembled local typed candidates, NOT complete A inventory."""
    source_lane:str
    instrument_id:str
    snapshot_id:str
    cutoff:str
    rules_hash:str
    requirements_sha256:str
    event_state_sha256:str
    pa_candidates:tuple
    g_candidates:tuple
    active_event_ids:tuple
    terminal_event_ids:tuple

    @property
    def initial_active_seed_verified(self):return False
    @property
    def actual_current_inventory_complete(self):return False

def _assemble_local_candidate_scope(review,frames,asset,cutoff,*,synthetic):
    """Internal assembly consumes only freshly recomputed same-lane rows.

    Preserve immutable canonical state. No duplicate/expired/unknown path
    can create a current candidate. A complete older inventory is still a
    necessary independent proof before instantiating CandidateInventory.
    """
    from .runner import PACandidate,GCandidate
    from .current_event_candidate_v2 import _canonical
    _need(review.get('technical_slot_coverage_complete')is True and review.get('status')==
          ('SYNTHETIC_SLOT_COVERAGE_REHEARSED_ONLY' if synthetic else 'ACTUAL_TECHNICAL_SLOT_COVERAGE_ONLY')
          and review.get('actual_source_verified')is (not synthetic),'V2_LOCAL_ASSEMBLY_EXACT_RECOMPUTED_SLOT_COVERAGE_REQUIRED')
    scope=review['requirement_scope'];slots=review['required_slot_objects'];rows=review['rows'];c=_utc(cutoff)
    _need(scope['instrument_id']==asset['instrument_id'] and scope['cutoff']==_iso(c) and
          review['requirements_sha256']==_digest({'scope':scope,'cutoffs':review['required_cutoffs'],'slots':[asdict(s) for s in slots]}),
          'V2_LOCAL_ASSEMBLY_EXACT_REQUIREMENT_SCOPE_MISMATCH')
    by={s.slot_id:s for s in slots}
    _need(len(by)==len(slots)==len(rows) and {r['slot_id'] for r in rows}==set(by),'V2_LOCAL_ASSEMBLY_MISSING_DUPLICATE_EXTRA_SLOT')
    pc=[];gc=[];active=[];terminal=[];summaries=[];seen=set()
    for r in rows:
        s=by[r['slot_id']];kind=r['kind'];eid=r.get('canonical_event_id');candidate=r.get('candidate');last=_utc(r.get('last_bar'))
        latest=_utc(frames[s.timeframe].index[-1])
        _need(kind in ('NO_BIRTH','TERMINAL','PENDING','CURRENT') and last is not None and _utc(s.cutoff)<=last<=latest,
              'V2_LOCAL_ASSEMBLY_UNKNOWN_OR_FUTURE_SLOT_STATE')
        if kind=='NO_BIRTH':
            _need(eid is None and candidate is None and last==_utc(s.cutoff),'V2_LOCAL_ASSEMBLY_NEGATIVE_SLOT_CONTRADICTS_BIRTH')
        else:
            _need(eid==_canonical(s,'PA' if s.method=='PA' else s.rule) and eid not in seen,
                  'V2_LOCAL_ASSEMBLY_CANONICAL_EVENT_DUPLICATED_OR_MISMATCHED')
            seen.add(eid)
            if kind=='TERMINAL':
                _need(candidate is None,'V2_LOCAL_ASSEMBLY_TERMINAL_CANDIDATE_FORBIDDEN');terminal.append(eid)
            else:
                _need(last==latest,'V2_LOCAL_ASSEMBLY_ACTIVE_STATE_NOT_LATEST')
                active.append(eid)
            if kind=='PENDING':_need(candidate is None,'V2_LOCAL_ASSEMBLY_PENDING_CANDIDATE_FORBIDDEN')
            if kind=='CURRENT':
                if s.method=='PA':
                    _need(type(candidate)is PACandidate and candidate.candidate_id==eid and candidate.signal_idx==s.signal_idx
                          and candidate.direction==s.direction and candidate.pattern_name==s.rule
                          and candidate.historical.snapshot_id==s.snapshot_id and candidate.historical.zone.zone_id==s.zone_id
                          and candidate.historical.zone.zone_version==s.zone_version
                          and _utc(candidate.context.analysis_cutoff)==c and candidate.quote_archive.evidence_kind==('SYNTHETIC' if synthetic else 'ACTUAL'),
                          'V2_LOCAL_ASSEMBLY_PA_TYPED_CURRENT_SCOPE_MISMATCH')
                    pc.append(candidate)
                else:
                    _need(type(candidate)is GCandidate and candidate.candidate_id==eid and candidate.request.path==s.rule
                          and candidate.request.synthetic_fixture is synthetic and candidate.request.frame.snapshot_id==s.snapshot_id
                          and candidate.request.frame.instrument_id==s.instrument_id and candidate.request.frame.timeframe==s.timeframe
                          and candidate.request.frame.bars.equals(frames[s.timeframe]) and candidate.request.zone.zone.zone_id==s.zone_id
                          and candidate.request.zone.zone.version==s.zone_version and _utc(candidate.request.cutoff)==c,
                          'V2_LOCAL_ASSEMBLY_G_TYPED_CURRENT_SCOPE_MISMATCH')
                    gc.append(candidate)
        summaries.append([s.slot_id,kind,eid,_iso(last)])
    # Immutable state membership excludes pending/terminal from candidates;
    # exact older active-state proof remains necessary for full inventory.
    return V2LocalCandidateSet('SYNTHETIC_ONLY' if synthetic else 'ACTUAL_REVIEW_ONLY',scope['instrument_id'],
        scope['snapshot_id'],scope['cutoff'],scope['rules_hash'],review['requirements_sha256'],
        _digest(sorted(summaries)),tuple(sorted(pc,key=lambda x:x.candidate_id)),tuple(sorted(gc,key=lambda x:x.candidate_id)),
        tuple(sorted(active)),tuple(sorted(terminal)))

def assemble_actual_v2_candidate_scope(frames,asset,*,snapshot_id,cutoff,rules_hash,catalog_clocks,slot_inputs=()):
    """Actual local assembly directly replays all typed slot inputs.

    Cannot be called with caller-provided coverage, candidate lists or
    detached JSON. It returns no complete CandidateInventory while actual
    preceding active-state exhaustiveness is unproved.
    """
    review=audit_actual_v2_slot_coverage(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules_hash,
            catalog_clocks=catalog_clocks,slot_inputs=slot_inputs)
    if review.get('technical_slot_coverage_complete') is not True:
        return {'status':'BLOCKED','reason':'V2_ACTUAL_LOCAL_SLOT_SCOPE_INCOMPLETE','local_candidates':None,
                'initial_active_seed_verified':False,'actual_current_inventory_complete':False}
    local=_assemble_local_candidate_scope(review,frames,asset,cutoff,synthetic=False)
    return {'status':'ACTUAL_LOCAL_TYPED_CANDIDATES_ONLY','local_candidates':local,
            'initial_active_seed_verified':False,'actual_current_inventory_complete':False,
            'reason':'ACTUAL_COMPLETE_PRIOR_V2_ACTIVE_SEED_REDERIVATION_UNAVAILABLE'}

def _prior_seed_reference(reference,*,asset,rules_hash,analysis_at):
    if reference is None:return 'FORMAL_A_CURRENT_COMPLETE_PRIOR_V2_ACTIVE_SEED_REDERIVATION_UNAVAILABLE'
    from src.production.lifecycle.formal_current_inventory_state import SCHEMA,ACTUAL,digest,_event,_payload,SHA,iso
    _need(type(reference)is dict and reference.get('current_verified')is False,
          'FORMAL_A_CURRENT_PRIOR_SEED_REFERENCE_INVALID_OR_CLAIMED_CURRENT')
    if reference.get('status') in ('FORMAL_STATE_SEED_MISSING','FORMAL_STATE_SEED_CORRUPT_OR_UNKNOWN'):
        _need(reference.get('payload')is None,'FORMAL_A_CURRENT_PRIOR_SEED_REFERENCE_PAYLOAD_CONFLICT')
        return 'FORMAL_A_CURRENT_COMPLETE_PRIOR_V2_ACTIVE_SEED_REDERIVATION_UNAVAILABLE'
    p=reference.get('payload')
    _need(reference.get('status')=='FORMAL_STATE_PRIOR_CHECKPOINT_NEEDS_INDEPENDENT_REPLAY'
          and type(p)is dict and p.get('schema')==SCHEMA and p.get('lane')==ACTUAL
          and p.get('instrument_id')==asset.get('instrument_id') and p.get('rules_hash')==rules_hash
          and digest(p)==reference.get('payload_sha256') and _utc(p.get('decision_at')) is not None
          and _utc(p['decision_at'])<_utc(analysis_at) and type(p.get('events'))is dict
          and set(p)=={'schema','lane','instrument_id','source_snapshot_id','decision_at','market_as_of','rules_hash',
                       'period_receipts','runtime_binding_sha256','events','prior_checkpoint_sha256'}
          and isinstance(p.get('runtime_binding_sha256'),str) and SHA.fullmatch(p['runtime_binding_sha256'])
          and (p['prior_checkpoint_sha256'] is None or isinstance(p['prior_checkpoint_sha256'],str) and SHA.fullmatch(p['prior_checkpoint_sha256'])),
          'FORMAL_A_CURRENT_PRIOR_SEED_REFERENCE_SCOPE_OR_HASH_INVALID')
    # Revalidate the existing original checkpoint's complete receipt shape,
    # but do NOT mistake this historical packet for fresh source authority.
    expected=_payload(ACTUAL,asset['instrument_id'],p['source_snapshot_id'],p['decision_at'],p['market_as_of'],
        p['period_receipts'],asset['required_execution'],runtime_binding=p['runtime_binding_sha256'])
    _need(all(p['events'].get(k)==v for k,v in expected['events'].items())
          and all(v.get('status') in TERMINAL for k,v in p['events'].items() if k not in expected['events']),
          'FORMAL_A_CURRENT_PRIOR_SEED_EVENT_MEMBERSHIP_INVALID')
    # Existing SQLite original checkpoint event validation is useful as a
    # lookup integrity check only. Validate canonical event IDs and versions.
    for eid,e in p['events'].items():
        tf=e.get('timeframe');receipt=p['period_receipts'][tf]
        last=iso(receipt['step_receipts'][-1]['as_of'])
        _need(tf in asset.get('required_execution',()) and eid==e.get('event_id'),
              'FORMAL_A_CURRENT_PRIOR_SEED_EVENT_SCOPE_INVALID')
        _event(e,asset['instrument_id'],tf,last)
    return 'FORMAL_A_CURRENT_PRIOR_SEED_REFERENCE_VALID_NEEDS_INDEPENDENT_V2_REPLAY'

def build_verified_current_contexts(group,requirements,*,asset,frames,analysis_at,slot_inputs=(),catalog_clocks=None,prior_seed_reference=None,complete_source=None,prior_v2_seed_reference=None):
    """Actual A consumer entry; no caller proof can set complete seed.

    Existing product has no source-independent, complete immutable earlier
    V2 active-event replay producer. Keep V1 runner contract unchanged and
    don't create CandidateInventory/VerifiedAssetContexts from partial data.
    """
    if complete_source is not None:
        # Complete source is raw typed evidence, not a caller-asserted
        # CandidateInventory, prior result JSON, or a rolling requirement map.
        from .current_v2_genesis_contexts import V2GenesisAssetInputs,build_verified_v2_genesis_contexts
        _need(type(complete_source)is V2GenesisAssetInputs and complete_source.asset==asset
              and complete_source.snapshot_id==group.snapshot_id and complete_source.frames is frames
              and requirements is None and catalog_clocks is None and not slot_inputs
              and prior_seed_reference is None,'V2_CURRENT_COMPLETE_SOURCE_SCOPE_OR_MIXED_LANE')
        built=build_verified_v2_genesis_contexts(frames,asset,snapshot_id=group.snapshot_id,
            cutoff=analysis_at,rules_hash=group.rules_hash,genesis_request=complete_source.genesis_request,
            genesis_evidence=complete_source.genesis_evidence,freshness_evidence=complete_source.freshness_evidence,
            catalog_clocks=complete_source.catalog_clocks,slot_inputs=complete_source.slot_inputs,
            slot_input_source=complete_source.slot_input_source,native_calendar=complete_source.native_calendar)
        _need(built.get('status')=='ACTUAL_V2_COMPLETE_GENESIS_CURRENT_CONTEXTS',
              built.get('reason','V2_CURRENT_COMPLETE_SOURCE_REPLAY_UNVERIFIED'))
        proof=built['verified_contexts']
        from src.production.lifecycle.formal_v2_inventory_state import verify_recomputed_prior_v2
        verify_recomputed_prior_v2(proof,prior_v2_seed_reference)
        return proof
    _need(prior_v2_seed_reference is None,'V2_CURRENT_PRIOR_WITHOUT_COMPLETE_SOURCE_REPLAY')
    seed_reason=_prior_seed_reference(prior_seed_reference,asset=asset,rules_hash=group.rules_hash,analysis_at=analysis_at)
    if catalog_clocks is not None:
        review=audit_actual_v2_slot_coverage(frames,asset,snapshot_id=group.snapshot_id,cutoff=analysis_at,
            rules_hash=group.rules_hash,catalog_clocks=catalog_clocks,slot_inputs=slot_inputs)
        if review.get('technical_slot_coverage_complete')is not True:
            raise ValueError('FORMAL_A_CURRENT_EXACT_SLOT_LIFECYCLE_COVERAGE_UNVERIFIED')
    raise ValueError(seed_reason)

def rehearse_v2_slot_coverage(frames,asset,*,snapshot_id,cutoff,rules_hash,synthetic_snapshots,synthetic_gr_requests=None,synthetic_pa_inputs=None,synthetic_gb_requests=None):
    """Deterministic source-independent synthetic local scope exercise.

    No hand-entered slot outcomes: re-enumerate actual frozen pattern/role
    rules then run original PA/G technical kernels. The current candidate
    mapper's separate synthetic quote tests never gain actual authority.
    """
    from src.production.g import FrozenZone,Obstacle,replay_g
    from src.production.pa import PAContext,evaluate_pa
    from src.production.structure.formal_obstacle_v2 import _rows
    from .historical_lifecycle_v2 import rehearse_g_reversal
    from .gb_lifecycle_phase_v2 import replay_phase_v2
    req=rehearse_v2_requirements(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules_hash,synthetic_snapshots=synthetic_snapshots)
    if req.get('synthetic_requirements_rehearsed')is not True:
        return {'status':'NOT_RUN','actual_source_verified':False,'technical_slot_coverage_complete':False,'formal_exhaustive':False,
                'live_inventory_ready':False,'formal_A_board_complete':False,'M5':'LOCKED','reasons':req.get('reasons',[])}
    return _rehearse_recomputed_requirements(req,frames,asset,cutoff,synthetic_snapshots,synthetic_gr_requests,synthetic_pa_inputs,synthetic_gb_requests)

def _rehearse_recomputed_requirements(req,frames,asset,cutoff,synthetic_snapshots,synthetic_gr_requests,synthetic_pa_inputs=None,synthetic_gb_requests=None):
    from src.production.g import FrozenZone,Obstacle,replay_g
    from src.production.pa import PAContext,evaluate_pa
    from src.production.structure.formal_obstacle_v2 import _rows
    from .historical_lifecycle_v2 import rehearse_g_reversal
    from .gb_lifecycle_phase_v2 import replay_phase_v2
    rows=[];synthetic_gr_requests={} if synthetic_gr_requests is None else synthetic_gr_requests
    if not isinstance(synthetic_gr_requests,Mapping) or set(synthetic_gr_requests)-{s.slot_id for s in req['slots'] if s.rule in ('G1','G2')}:
        return {**_aggregate(req,[],synthetic=True),'status':'NOT_RUN','technical_slot_coverage_complete':False,
                'reason':'SYNTHETIC_GR_EXTRA_OR_WRONG_SLOT_INPUT'}
    synthetic_gb_requests={} if synthetic_gb_requests is None else synthetic_gb_requests
    if not isinstance(synthetic_gb_requests,Mapping) or set(synthetic_gb_requests)-{s.slot_id for s in req['slots'] if s.rule in ('G3','G4')}:
        return {**_aggregate(req,[],synthetic=True),'status':'NOT_RUN','technical_slot_coverage_complete':False,
                'reason':'SYNTHETIC_GB_EXTRA_OR_WRONG_SLOT_INPUT'}
    synthetic_pa_inputs={} if synthetic_pa_inputs is None else synthetic_pa_inputs
    if not isinstance(synthetic_pa_inputs,Mapping) or set(synthetic_pa_inputs)-{s.slot_id for s in req['slots'] if s.method=='PA' and s.zone_id is not None}:
        return {**_aggregate(req,[],synthetic=True),'status':'NOT_RUN','technical_slot_coverage_complete':False,
                'reason':'SYNTHETIC_PA_EXTRA_OR_WRONG_SLOT_INPUT'}
    for s in req['slots']:
        try:
            f=frames[s.timeframe];i=s.signal_idx
            prior=synthetic_snapshots[(s.timeframe,s.prior_as_of)];signal=synthetic_snapshots[(s.timeframe,s.cutoff)]
            z=next((z for z in prior.zones if z.zone_id==s.zone_id),None)
            if s.method=='PA':
                if z is not None:
                    from .pa_genesis_synthetic import rehearse_synthetic_current_pa
                    r=rehearse_synthetic_current_pa(s,frames,asset,cutoff,prior,signal,synthetic_pa_inputs.get(s.slot_id))
                    if r.get('status')=='SYNTHETIC_PA_ALL_EIGHT_CURRENT_MAPPED':
                        rows.append(_row(s,'CURRENT','SYNTHETIC_ORIGINAL_PA_TYPED_ALL_EIGHT_MAPPED',
                            event_id=r['canonical_event_id'],candidate=r['candidate'],last_bar=f.index[-1]))
                    elif r.get('status')=='SYNTHETIC_PA_ORIGINAL_TECHNICAL_NEGATIVE':
                        rows.append(_row(s,'NO_BIRTH','ORIGINAL_PA_TECHNICAL_NEGATIVE',last_bar=s.cutoff))
                    else:rows.append(_unknown(s,_clean_reason(r.get('reason'))))
                    continue
                r=evaluate_pa(f.iloc[:i+1],s.direction,i,None,signal.obstacles,PAContext(asset['symbol'],s.timeframe,
                    zone_set_verified=True,obstacles_verified=True,analysis_cutoff=signal.as_of),cutoff_idx=i,pattern_name=s.rule)
                rows.append(_row(s,'NO_BIRTH','ORIGINAL_PA_COMPLETE_NO_ZONE_NEGATIVE',last_bar=s.cutoff) if
                            r.A_pass=='FALSE' and r.PA_Signal=='FALSE' else _unknown(s,'SYNTHETIC_PA_NO_ZONE_NEGATIVE_UNVERIFIED'))
                continue
            _need(z is not None,'SYNTHETIC_G_SAME_ORIGINAL_ZONE_REQUIRED')
            frozen=FrozenZone.from_structure(z,f,frozen_idx=i-1,valid=True)
            obs=tuple(Obstacle(id,*b,role,stars,kind,True,int(f.index.searchsorted(max(_utc(conf),_utc(cre)),side='left')),True)
                      for id,b,role,stars,kind,conf,cre in _rows(signal.universe))
            if s.rule in ('G1','G2'):
                r=rehearse_g_reversal(s,f.iloc[:i+1],frozen,obs,symbol=asset['symbol'],tick_size=asset['tick_size'])
                if r.get('status')=='NO_BIRTH_TECHNICALLY_VERIFIED':rows.append(_row(s,'NO_BIRTH','ORIGINAL_GR_NO_BIRTH_VERIFIED',last_bar=s.cutoff))
                elif r.get('status')=='TECHNICAL_BIRTH_DERIVED' and i==len(f)-1:
                    rows.append(_row(s,'PENDING','ORIGINAL_GR_WAIT_CONFIRM_AT_LATEST_CLOSE',event_id=r['event']['event_id'],last_bar=s.cutoff))
                elif r.get('status')=='TECHNICAL_BIRTH_DERIVED':
                    from .historical_lifecycle_v2 import rehearse_gr_clean_confirmed_window
                    from .g_adapter import GAdapterInput,run_g_adapter
                    from .current_event_candidate_v2 import _g_current_plan,_gr_binding
                    from .runner import GCandidate
                    conf=None;ci=None
                    for j in range(i+1,min(i+3,len(f)-1)+1):
                        conf=rehearse_g_reversal(s,f.iloc[:j+1],frozen,obs,symbol=asset['symbol'],tick_size=asset['tick_size'],confirmation_wait=True)
                        state=(conf.get('event') or {}).get('status')
                        if state!='WAIT_CONFIRM':ci=j;break
                    state=(conf.get('event') or {}).get('status') if conf else None
                    if state in TERMINAL:
                        rows.append(_row(s,'TERMINAL','ORIGINAL_GR_PRECONFIRM_TERMINAL',event_id=conf['event']['event_id'],last_bar=conf['event']['last_bar_time']));continue
                    if state=='WAIT_CONFIRM' and _utc(conf['event']['last_bar_time'])==_utc(f.index[-1]):
                        rows.append(_row(s,'PENDING','ORIGINAL_GR_WAIT_CONFIRM_AT_LATEST_CLOSE',event_id=conf['event']['event_id'],last_bar=f.index[-1]));continue
                    requests=synthetic_gr_requests.get(s.slot_id,())
                    _need(state=='CONFIRMED' and ci is not None and type(requests)is tuple and requests
                          and len(requests)==min(len(f)-1,ci+6)-ci,'SYNTHETIC_GR_LATER_TRANSITION_EVIDENCE_NOT_SUPPLIED')
                    for n,q in enumerate(requests,1):
                        _need(type(q)is GAdapterInput and q.synthetic_fixture is True and q.zone.zone==frozen
                              and q.obstacles.obstacles==obs and q.frame.bars.equals(f.iloc[:ci+n+1]),
                              'SYNTHETIC_GR_TYPED_CURRENT_PREFIX_OR_ORIGIN_MISMATCH')
                    h=rehearse_gr_clean_confirmed_window(s,conf['event'],ci,requests)
                    _need(h.get('status')=='CONFIRMED_CLEAN_WINDOW_REHEARSED','SYNTHETIC_GR_ORIGINAL_QUOTE_LIFECYCLE_UNVERIFIED')
                    ev=h['event']
                    if ev['status'] in TERMINAL:
                        rows.append(_row(s,'TERMINAL','ORIGINAL_GR_VERIFIED_SIXTH_CLOSE',event_id=ev['event_id'],last_bar=ev['last_bar_time']));continue
                    q=requests[-1];_need(q.frame.bars.equals(f) and _utc(q.cutoff)==_utc(cutoff),'SYNTHETIC_GR_CURRENT_DECISION_MISMATCH')
                    g,decision=_g_current_plan(s,run_g_adapter(q),asset,len(f)-1,synthetic=True)
                    _gr_binding(s,ev,g,f.index[-1],len(f)-1)
                    rows.append(_row(s,'CURRENT','SYNTHETIC_ORIGINAL_TYPED_CURRENT_EVENT_MAPPED',event_id=ev['event_id'],
                        candidate=GCandidate(ev['event_id'],q),last_bar=f.index[-1]))
                else:rows.append(_unknown(s,'SYNTHETIC_GR_ORIGINAL_SIGNAL_UNVERIFIED'))
            else:
                g=replay_g(f.iloc[:i+1],frozen,obs,instrument=asset['symbol'],timeframe=s.timeframe,tick_size=asset['tick_size'],
                    obstacles_complete=True,history_complete=True)[s.rule]
                if (g.status=='WATCH' and g.signal_idx is None and g.breakout_idx is None and g.confirmation_idx is None
                    and not g.flags and g.last_status_idx==i and all(g.gates.get(k)is True for k in ('history','timeframe','zone','active'))
                    and g.transitions[-1]['reason']=='AWAIT_FIRST_TOUCH_OR_CLOSED_BREAKOUT'):
                    rows.append(_row(s,'NO_BIRTH','ORIGINAL_GB_NO_BIRTH_VERIFIED',last_bar=s.cutoff))
                elif i==len(f)-1:
                    p=replay_phase_v2(f,frozen,obs,instrument_id=s.instrument_id,instrument=asset['symbol'],timeframe=s.timeframe,
                        tick_size=asset['tick_size'],path=s.rule,expected_bar_ends=f.index,obstacles_complete=True)
                    if p.get('status')=='WAIT_RETEST' and p.get('phase_clock_verified')is True:
                        rows.append(_row(s,'PENDING','ORIGINAL_GB_WAIT_RETEST_AT_LATEST_CLOSE',event_id=p['canonical_birth_v1']['event_id'],last_bar=s.cutoff))
                    else:rows.append(_unknown(s,'SYNTHETIC_GB_BIRTH_OR_TRANSITION_UNVERIFIED'))
                else:
                    from .gb_confirmed_quote_v2 import rehearse_gb_clean_confirmed_window
                    from .g_adapter import GAdapterInput,run_g_adapter
                    from .current_event_candidate_v2 import _g_current_plan,_gb_binding
                    from .runner import GCandidate
                    p=replay_phase_v2(f,frozen,obs,instrument_id=s.instrument_id,instrument=asset['symbol'],timeframe=s.timeframe,
                        tick_size=asset['tick_size'],path=s.rule,expected_bar_ends=f.index,obstacles_complete=True)
                    _need(p.get('phase_clock_verified') is True and p.get('breakout_index')==i,'SYNTHETIC_GB_ORIGINAL_PHASE_UNVERIFIED')
                    eid=p['canonical_birth_v1']['event_id'];ci=p.get('confirmation_index');last=len(f)-1
                    if ci is None:
                        if p['status'] in TERMINAL:
                            rows.append(_row(s,'TERMINAL','ORIGINAL_GB_PRE_RETEST_TERMINAL',event_id=eid,last_bar=f.index[p['last_processed_index']]));continue
                        if p['status']=='WAIT_RETEST' and p['last_processed_index']==last:
                            rows.append(_row(s,'PENDING','ORIGINAL_GB_WAIT_RETEST_AT_LATEST_CLOSE',event_id=eid,last_bar=f.index[-1]));continue
                        rows.append(_unknown(s,'SYNTHETIC_GB_RETEST_OR_ORDER_UNKNOWN'));continue
                    end=min(last,ci+6);requests=synthetic_gb_requests.get(s.slot_id,())
                    _need(type(requests)is tuple and requests and len(requests)==end-ci,'SYNTHETIC_GB_LATER_TRANSITION_EVIDENCE_NOT_SUPPLIED')
                    for n,q in enumerate(requests,1):
                        _need(type(q)is GAdapterInput and q.synthetic_fixture is True and q.zone.zone==frozen
                              and q.obstacles.obstacles==obs and q.frame.bars.equals(f.iloc[:ci+n+1]),
                              'SYNTHETIC_GB_TYPED_CURRENT_PREFIX_OR_ORIGIN_MISMATCH')
                    h=rehearse_gb_clean_confirmed_window(requests,allow_verified_terminal=True)
                    _need(h.get('status') in ('SYNTHETIC_CLEAN_GB_WINDOW','SYNTHETIC_TERMINAL_GB_WINDOW'),
                          'SYNTHETIC_GB_ORIGINAL_QUOTE_LIFECYCLE_UNVERIFIED')
                    if h.get('original_status') in TERMINAL:
                        rows.append(_row(s,'TERMINAL','ORIGINAL_GB_VERIFIED_TYPED_TERMINAL',event_id=eid,
                            last_bar=h['closed_bar_receipts'][-1]['closed_bar_at']));continue
                    q=requests[-1]
                    _need(q.frame.bars.equals(f) and _utc(q.cutoff)==_utc(cutoff),'SYNTHETIC_GB_CURRENT_DECISION_MISMATCH')
                    native,_=_g_current_plan(s,run_g_adapter(q),asset,last,synthetic=True)
                    _gb_binding(s,p,native,g,last)
                    rows.append(_row(s,'CURRENT','SYNTHETIC_ORIGINAL_TYPED_GB_CURRENT_EVENT_MAPPED',event_id=eid,
                        candidate=GCandidate(eid,q),last_bar=f.index[-1]))
        except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError) as ex:
            rows.append(_unknown(s,_clean_reason(str(ex))))
    review=_aggregate(req,rows,synthetic=True)
    if review.get('technical_slot_coverage_complete')is True:
        review['local_candidates']=_assemble_local_candidate_scope(review,frames,asset,cutoff,synthetic=True)
    return review
