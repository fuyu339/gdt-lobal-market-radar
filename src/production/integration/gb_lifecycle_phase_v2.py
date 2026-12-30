"""GB-only two-clock technical lifecycle projection, additive to V1.

Original G replay remains authoritative for candle semantics. This adapter
binds each completed prefix independently; neither V1 TTL nor its persisted
events are modified. B wait is six complete bars, C tracking is a separate
six complete bars. No quote, order, fill, formal inventory/signing authority.
"""
from copy import deepcopy
from src.production.g import replay_g
from src.production.integration.g_adapter import prefix_digest
from src.production.integration.gb_lifecycle_bridge import bridge,_blank
from src.production.lifecycle import DEFAULT_TTL

TERMINAL={'INVALID','EXPIRED','MISSED','COMPLETED','UNKNOWN','PATH_UNKNOWN','NOT_APPLICABLE'}
RETEST_TTL=DEFAULT_TTL['GB_WAIT_RETEST'];CONFIRMED_TTL=DEFAULT_TTL['CONFIRMED']

def replay_phase_v2(bars,zone,obstacles=(),*,instrument_id,instrument,timeframe,tick_size,path,expected_bar_ends,obstacles_complete=False):
    """Replay exact B prefix, then each completed prefix through terminal.
    Existing V1 birth is immutable. V2 technical state is separate; it is
    never serialized as a V1 _birth_error transaction or admitted A entry.
    """
    # V1 bridge validates explicit calendar, original B and frozen barriers.
    checked=bridge(bars,zone,obstacles,instrument_id=instrument_id,instrument=instrument,timeframe=timeframe,
        tick_size=tick_size,path=path,expected_bar_ends=expected_bar_ends,obstacles_complete=obstacles_complete)
    if checked['canonical_birth']is None:return {**_blank(checked['reason']),'schema':'GDT_GB_PHASE_V2','phase_clock_verified':False}
    i=checked['breakout_index'];birth=deepcopy(checked['canonical_birth']);target=birth['frozen']['target'];stop=birth['frozen']['stop']
    state={'schema':'GDT_GB_PHASE_V2','M5':'LOCKED','technical_only':True,'formal_trade_eligible':None,'formal_exhaustive':False,
        'live_inventory_ready':False,'actual_fill':None,'actual_pnl':None,'entry':None,'original_event_id':checked['original_event_id'],
        'canonical_birth_v1':birth,'breakout_index':i,'confirmation_index':None,'wait_retest_age':0,'confirmed_age':None,
        'phase':'WAIT_RETEST','status':'WAIT_RETEST','last_processed_index':i,'phase_clock_verified':True,
        'history':[],'reason':'ORIGINAL_B_PREFIX_BIRTH_ONLY'}
    def blocked(reason):
        return {**state,'status':'BLOCKED','phase_clock_verified':False,'reason':reason}
    for j in range(i+1,min(len(bars)-1,i+RETEST_TTL+CONFIRMED_TTL)+1):
        e=replay_g(bars.iloc[:j+1],zone,obstacles,instrument=instrument,timeframe=timeframe,tick_size=tick_size,
            obstacles_complete=obstacles_complete,history_complete=True)[path]
        if e.event_id!=state['original_event_id']or e.breakout_idx!=i or e.pre_stop!=stop or e.target!=target:
            return blocked('PREFIX_OR_FROZEN_BARRIERS_CHANGED')
        if e.effective_entry is not None or e.confirmation_price is not None or e.eligible is True:
            return blocked('UNREQUESTED_EXECUTION_EVIDENCE')
        c=e.confirmation_idx;prior_c=state['confirmation_index']
        observed='PATH_UNKNOWN'if 'PATH_UNKNOWN'in e.flags else e.status
        if prior_c is not None and c!=prior_c:return blocked('CONFIRMATION_CLOCK_CHANGED')
        if c is not None:
            if not i<c<=i+RETEST_TTL or c>j or e.stop!=stop:return blocked('FIRST_RETEST_CLOCK_OR_STOP_WIDENED')
            if prior_c is None and c!=j:return blocked('RETROSPECTIVE_CONFIRMATION_NOT_ACCEPTED')
            state.update(confirmation_index=c,wait_retest_age=c-i,confirmed_age=j-c,phase='POST_CONFIRM_TRACKING')
            if j-c>=CONFIRMED_TTL and observed not in TERMINAL:return blocked('ORIGINAL_POST_CONFIRM_SIXTH_BAR_NOT_TERMINAL')
        else:
            state.update(wait_retest_age=j-i,confirmed_age=None,phase='WAIT_RETEST')
            if j-i>=RETEST_TTL and observed not in TERMINAL:return blocked('ORIGINAL_RETEST_SIXTH_BAR_NOT_TERMINAL')
        if observed not in TERMINAL|{'WAIT_RETEST','CONFIRMED','WAIT_ENTRY'}:return blocked('ORIGINAL_STATUS_UNSUPPORTED')
        # Record the actual processed event prefix. Earlier terminal cannot
        # revive even if a whole later replay would recalculate current ADX.
        state.update(status=observed,last_processed_index=j,reason='ORIGINAL_PREFIX_TECHNICAL_STATE_ONLY')
        state['history'].append({'index':j,'prefix_sha256':prefix_digest(bars,j),'phase':state['phase'],
            'wait_retest_age':state['wait_retest_age'],'confirmed_age':state['confirmed_age'],'status':observed})
        if observed in TERMINAL:break
    return state
