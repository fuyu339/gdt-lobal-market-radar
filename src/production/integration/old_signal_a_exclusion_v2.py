"""Per-proven-old-signal CURRENT A exclusion, never historical seed closure.

Original PA/G kernels bound live qualification by signal/confirmation clocks.
Historical UNKNOWN is preserved; no expiry or earlier outcome inferred.
An actual result requires fresh current legal source and an independently
rederived original positive birth, not a stored event age or label.
"""
from dataclasses import dataclass
import sqlite3,pandas as pd
from src.production.integration.historical_inventory import CandidateSlot
from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.structure.formal_replay import _availability_digests
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest,_approved_current_source
from src.production.integration.gb_actual_phase_v2 import project_actual_gb
from src.production.lifecycle import DEFAULT_TTL

@dataclass(frozen=True)
class OldSignalExclusionInput:
    slot:CandidateSlot
    source:ActualAttentionRequest
    freshness:object
    prior_clock:V2SnapshotClockEvidence
    signal_clock:V2SnapshotClockEvidence
    native_calendar:object|None=None
    pa_prepared:object|None=None

def _utc(x):
    t=pd.Timestamp(x)
    if pd.isna(t) or t.tz is None:raise ValueError('OLD_SIGNAL_CLOCK_UNAWARE')
    return t.tz_convert('UTC')
def _unknown(reason):
    return {'schema':'GDT_OLD_SIGNAL_CURRENT_A_EXCLUSION_V2','status':'UNKNOWN','reason':reason,'M5':'LOCKED',
            'actual_source_verified':False,'current_original_A_eligible':None,
            'historical_state':'UNCHANGED_UNKNOWN_OR_ORIGINAL','initial_active_seed_verified':False,
            'historical_exhaustive':False,'formal_exhaustive':False,'live_inventory_ready':False,'actual_fill':None}

def _bound(slot,age):
    # PA E1–E7 track relative to original signal; PA+ is an enhancement,
    # E8 hypothetical. G confirmation must occur within the original S/B
    # window; no confirmation => cannot become eligible after the window.
    # This is a minimum possible confirmed age, not a fabricated actual C.
    wait=0 if slot.method=='PA' else DEFAULT_TTL['GR_WAIT_CONFIRM'] if slot.rule in ('G1','G2') else DEFAULT_TTL['GB_WAIT_RETEST']
    return age-wait

def prove_old_signal_not_current_A(inp):
    """Exact per-event original positive birth plus current closed calendar.

    Does not show all old events have been enumerated. §30.7 and original
    first-run complete prior-state gate remain mandatory. Cannot be used as
    proof that the old state is empty/resolved or the whole A board is full.
    """
    try:
        if type(inp)is not OldSignalExclusionInput or type(inp.slot)is not CandidateSlot or type(inp.source)is not ActualAttentionRequest:
            return _unknown('OLD_SIGNAL_TYPED_INPUT_REQUIRED')
        s=inp.slot;q=inp.source;a=inp.prior_clock;b=inp.signal_clock
        if (s.instrument_id,s.timeframe)!=(q.instrument_id,q.execution_tf) or (s.method,s.rule) not in (
            ('PA','PINBAR'),('PA','ENGULFING'),('G','G1'),('G','G2'),('G','G3'),('G','G4')):
            return _unknown('OLD_SIGNAL_ORIGINAL_SCOPE_UNKNOWN')
        if any(type(c)is not V2SnapshotClockEvidence or c.universe.root.lane!='ACTUAL_REVIEW_ONLY'
            or str(c.db_path)!=str(q.db_path) or c.universe.root.snapshot_id!=s.snapshot_id
            or c.universe.root.instrument_id!=s.instrument_id or c.universe.root.execution_timeframe!=s.timeframe
            or c.universe.root.rules_hash!=s.rules_hash for c in (a,b)) or a.registry_scope!=b.registry_scope:
            return _unknown('OLD_SIGNAL_ORIGINAL_TYPED_CLOCK_OR_SOURCE_UNKNOWN')
        from src.production.structure.formal_current_freshness import verify_actual_current_freshness,parse_registered
        freshness=verify_actual_current_freshness(q,inp.freshness,native_calendar=inp.native_calendar)
        if freshness.get('source_authority_verified') is not True or freshness.get('actual_latest_market_verified') is not True:
            return _unknown('OLD_SIGNAL_CURRENT_ACTUAL_FRESHNESS_UNPROVED')
        market,decision=_utc(q.market_as_of),_utc(q.decision_at)
        frames,source,_=_approved_current_source(q,market,decision,lambda *args,**kw:None,native_calendar=inp.native_calendar)
        fresh=parse_registered(inp.freshness)
        if (source!=fresh['source_id'] or historical_prefix_digests(frames,market)!=fresh['source_prefix_digests']
            or _availability_digests(frames,market,decision)!=fresh['source_availability_digests']):
            return _unknown('OLD_SIGNAL_CURRENT_SOURCE_REVISION_CHANGED')
        f=frames[s.timeframe];idx=pd.DatetimeIndex(f.index);i=s.signal_idx;sig=_utc(s.cutoff)
        if (type(i)is not int or not 0<=i<len(idx) or idx[i]!=sig or not idx.is_unique or not idx.is_monotonic_increasing
            or 'is_closed' not in f or not f.is_closed.eq(True).all()):
            return _unknown('OLD_SIGNAL_EXACT_CALENDAR_INDEX_UNPROVED')
        age=len(idx)-1-i
        if age<30:return _unknown('OLD_SIGNAL_NOT_BEFORE_CURRENT_30_BAR_WINDOW')
        prefix={tf:g.loc[g.index<=sig] for tf,g in frames.items()}
        # Each original birth implementation independently reopens actual
        # archived prior/signal root and checks frozen source bytes.
        if s.method=='PA':
            from src.production.integration.formal_v2_transport import PreparedRequest
            from src.production.integration.pa_inventory_v2_component import _paired,_exact_source
            from src.production.integration.pa_historical_lifecycle import birth_pa_paths
            prep=inp.pa_prepared
            if (type(prep)is not PreparedRequest or prep.historical.prior_clock!=a or prep.historical.signal_clock!=b
                or not _exact_source(prep,frames,s,sig)):
                return _unknown('OLD_PA_ORIGINAL_PREPARED_SIGNAL_UNVERIFIED')
            h=_paired(prep,s,_utc(b.decision_at))
            birth=birth_pa_paths(prefix,prep.asset,s,prep.context,h,known_at=b.decision_at,synthetic_fixture=False)
            eid=birth.get('canonical_pa_signal_event_id')
            if birth.get('lane')!='ACTUAL_REVIEW_ONLY' or birth.get('signal_state')!='TRUE' or not eid:
                return _unknown('OLD_PA_ORIGINAL_SIGNAL_BIRTH_UNVERIFIED')
        elif s.rule in ('G1','G2'):
            from src.production.integration.historical_lifecycle_v2 import derive_actual_g_reversal
            birth=derive_actual_g_reversal(s,prefix,a,b);eid=birth.get('canonical_event_id')
            if birth.get('actual_source_verified') is not True or birth.get('status')!='TECHNICAL_BIRTH_DERIVED' or not eid:
                return _unknown('OLD_GR_ORIGINAL_SIGNAL_BIRTH_UNVERIFIED')
        else:
            birth=project_actual_gb(s,prefix,{_utc(s.prior_as_of).isoformat():a,sig.isoformat():b},latest_decision_at=b.decision_at)
            phase=birth.get('phase_projection') or {};eid=(phase.get('canonical_birth_v1') or {}).get('event_id')
            if birth.get('actual_clock_binding_verified') is not True or birth.get('status')!='ACTUAL_TECHNICAL_PHASE' or phase.get('breakout_index')!=i or not eid:
                return _unknown('OLD_GB_ORIGINAL_B_BIRTH_UNVERIFIED')
        minimum=_bound(s,age)
        if minimum<DEFAULT_TTL['CONFIRMED']:return _unknown('OLD_ORIGINAL_CURRENT_ELIGIBILITY_BOUND_UNPROVED')
        return {**_unknown('ORIGINAL_SIGNAL_BEFORE_30_BAR_WINDOW_AND_LATEST_POSSIBLE_CONFIRMATION_PAST_SIX'),
                'status':'ACTUAL_OLD_ORIGINAL_SIGNAL_CURRENT_A_EXCLUDED','actual_source_verified':True,
                'current_original_A_eligible':False,'canonical_event_id':eid,'slot_id':s.slot_id,
                'complete_bars_since_original_signal':age,'minimum_possible_confirmed_age_if_confirmed':minimum,
                'not_a_historical_expiry_or_seed_receipt':True}
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,OSError,ImportError,sqlite3.Error):
        return _unknown('OLD_SIGNAL_SOURCE_OR_BIRTH_VERIFIER_UNAVAILABLE')
