"""Prospective G12 approach-only geometry, never a frozen trigger stop."""
from math import isfinite
from src.production.g import buffers

def prospective_layout(*,instrument,period,direction,lower,upper,current_close,atr_prior,tick_size,tick_basis):
    """Existing chapter28 buffer applied to the adverse structure edge solely
    as a provisional geometric invalidation boundary. Actual G1/G2 signal
    low/high and signal-time ATR do not yet exist. No execution/RR or score.
    """
    out={'scope':'G12_PROSPECTIVE_GEOMETRIC_BOUNDARY_ONLY','conditional_layout':None,
         'provisional_buffered_boundary':None,'provisional_distance_from_current_close':None,
         'prospective_tick_basis':None,'prospective_atr_basis':None,
         'trigger_required_for_frozen_protection':True,'actual_trigger_protection':None,
         'reference_RR':None,'future_target':None,'score_authority':False,'M5':'LOCKED',
         'reason':'PROSPECTIVE_GEOMETRY_UNPROVED'}
    if direction not in ('long','short') or period!='D1' or not all(type(x)in(int,float)and isfinite(x)and x>0 for x in (lower,upper,current_close))or lower>upper:return out
    edge=lower if direction=='long'else upper
    if (current_close<edge if direction=='long'else current_close>edge):return {**out,'reason':'ALREADY_ADVERSE_CLOSE'}
    out.update(conditional_layout=[lower,upper],reason='ZONE_LAYOUT_ONLY_TRIGGER_NOT_OBSERVED')
    if tick_basis not in ('OWNER_VERIFIED_TICK','EXPLICIT_CONDITIONAL_TICK') or not all(type(x)in(int,float)and isfinite(x)and x>0 for x in (atr_prior,tick_size)):return out
    q=buffers(instrument,period,tick_size,atr_prior)
    if q is None:return out
    boundary=edge-q[1]if direction=='long'else edge+q[1]
    if not isfinite(boundary)or boundary<=0:return out
    return {**out,'provisional_buffered_boundary':boundary,
        'provisional_distance_from_current_close':abs(current_close-boundary),
        'prospective_tick_basis':tick_basis,'prospective_atr_basis':'CURRENT_OBSERVATION_PREVIOUS_ATR20_NOT_FUTURE_SIGNAL_ATR',
        'reason':'PROVISIONAL_BUFFERED_ZONE_BOUNDARY_TRIGGER_SIGNAL_EXTREME_AND_ATR_NOT_YET_KNOWN'}
