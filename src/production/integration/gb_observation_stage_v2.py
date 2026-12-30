"""One original G-B identity, two observed stage labels, no rank authority.

The existing candidate calculator already replaces its nominal EARLY_AB row
with CONFIRMED_ABC (same physical key, distinct candidate-stage ID).
This adapter is intentionally separate: it binds stage continuity to the
original independently rederived B event, not a matching current chart row.
No scoring, writes, A-board, order or synthetic-to-actual promotion.
"""
from src.production.integration.gb_actual_phase_v2 import project_actual_gb
from src.production.integration.gb_lifecycle_phase_v2 import replay_phase_v2,RETEST_TTL,CONFIRMED_TTL,TERMINAL

def _unknown(reason):
    return {'schema':'GDT_GB_ONE_EVENT_OBSERVATION_STAGE_V2','status':'UNKNOWN','reason':reason,'M5':'LOCKED',
            'actual_source_verified':False,'canonical_event_id':None,'current_observations':[],
            'formal_trade_eligible':None,'formal_exhaustive':False,'live_inventory_ready':False,
            'actual_fill':None,'score_awarded':None}

def _observe(phase,actual):
    """Call only from one of the recomputation entrypoints below."""
    try:
        if phase.get('phase_clock_verified') is not True:return _unknown('ORIGINAL_B_C_PHASE_UNVERIFIED')
        birth=phase['canonical_birth_v1'];path=birth['strategy'];b=phase['breakout_index'];c=phase['confirmation_index']
        last=phase['last_processed_index'];status=phase['status'];eid=birth['event_id']
        if path not in ('G3','G4') or birth['status']!='WAIT_RETEST' or not eid or not phase['original_event_id']:
            return _unknown('ORIGINAL_GB_ID_OR_BIRTH_UNVERIFIED')
        early='G5' if path=='G3' else 'G6'
        if phase['wait_retest_age']!=(last-b if c is None else c-b) or (c is not None and (
            not b<c<=b+RETEST_TTL or phase['confirmed_age']!=last-c)):
            return _unknown('ORIGINAL_PHASE_CLOCK_INCONSISTENT')
        # Exact single authoritative identity across both labels; the audit
        # records when C became known, not a second event/birth.
        base={**_unknown('ORIGINAL_STAGE_OBSERVATION_ONLY_NO_A_OR_SCORE'),
            'actual_source_verified':actual,'canonical_event_id':eid,'original_event_id':phase['original_event_id'],
            'original_zone_version':birth['frozen']['zone_version'],'breakout_index':b,
            'confirmation_index':c,'wait_retest_age':phase['wait_retest_age'],'confirmed_age':phase['confirmed_age'],
            'last_processed_index':last,'original_status':status,
            'original_stage_history':[{'event_id':eid,'label':early,'index':b}]+
               ([] if c is None else [{'event_id':eid,'label':path,'index':c}]),
            'status':'TERMINAL_NO_CURRENT_OBSERVATION' if status in TERMINAL else 'OBSERVATION_ONLY'}
        if status in TERMINAL:
            if status in ('UNKNOWN','PATH_UNKNOWN','NOT_APPLICABLE'):
                base.update(status='UNKNOWN_TERMINAL_OR_UNRESOLVED_NO_CURRENT_OBSERVATION')
            return base
        if c is None and status=='WAIT_RETEST' and 0<=last-b<RETEST_TTL:
            base['current_observations']=[{'event_id':eid,'strategy':early,'phase':'EARLY_AB',
                  'formal_trade_eligible':False,'score_awarded':None,'observation_only':True}]
        elif c is not None and status in ('WAIT_ENTRY','CONFIRMED') and 0<=last-c<CONFIRMED_TTL:
            base['current_observations']=[{'event_id':eid,'strategy':path,'phase':'CONFIRMED_ABC',
                  'formal_trade_eligible':None,'score_awarded':None,'observation_only':True}]
        else:return _unknown('ORIGINAL_GB_STAGE_OR_EXPIRY_UNVERIFIED')
        return base
    except (ValueError,TypeError,KeyError,AttributeError):return _unknown('ORIGINAL_GB_STAGE_MALFORMED')

def observe_actual_gb_stage(slot,frames,clocks,*,latest_decision_at):
    """Always recompute independently verified actual original phase."""
    result=project_actual_gb(slot,frames,clocks,latest_decision_at=latest_decision_at)
    if result.get('actual_clock_binding_verified') is not True:return _unknown(result.get('reason'))
    if result.get('status')=='NO_BIRTH_TECHNICALLY_VERIFIED':
        return {**_unknown(result.get('reason')),'status':'NO_BIRTH_TECHNICALLY_VERIFIED',
                'actual_source_verified':True,'technical_no_birth':True}
    return _observe(result['phase_projection'],True)

def rehearse_gb_stage(bars,zone,obstacles=(),**options):
    """Explicit synthetic-only engineering lane, no real-source authority."""
    if not str(options.get('instrument_id','')).startswith('SYNTHETIC'):
        return _unknown('SYNTHETIC_ONLY_SCOPE_REQUIRED')
    phase=replay_phase_v2(bars,zone,obstacles,**options)
    return _observe(phase,False)
