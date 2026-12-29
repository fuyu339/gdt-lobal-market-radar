"""Prospective G12 approach-only geometry, never a frozen trigger stop."""
from math import isfinite
from src.production.g import buffers

def prospective_layout(*,instrument,period,direction,lower,upper,current_close,atr_prior,tick_size,tick_basis):
    """Existing chapter28 buffer applied to the adverse structure edge solely
    as a provisional geometric invalidation boundary. Actual G1/G2 signal
    low/high and signal-time ATR do not yet exist. Reference RR may use this boundary with explicit scope, never formal stop or score.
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
        'reference_buffer_basis':{'tick_size':tick_size,'atr_prior':atr_prior,'stop_buffer':q[1],'target_buffer':q[2],'current_close':current_close},
        'reason':'PROVISIONAL_BUFFERED_ZONE_BOUNDARY_TRIGGER_SIGNAL_EXTREME_AND_ATR_NOT_YET_KNOWN'}

def conditional_approach_prices(detail):
    """Current-owner private report only: invert the existing close-distance OR gate.
    Holding today's bounds and ATR constant is a scenario, not a predicted future
    role, touch, score, fill or formal signal. No persisted plan/score is changed.
    """
    from .hybrid_conditional_plan import _owned,_one,_g12_origin_scope
    from .g12_early_candidate import proximity
    from .hybrid_math import _stamp
    from math import isclose
    try:
        if (detail.get('strategy'),detail.get('direction')) not in (('G1','long'),('G2','short')) or detail.get('publication')!='BLOCKED_PRIVATE_ONLY' or detail.get('M5')!='LOCKED' or detail.get('actual_order') is not False or not _g12_origin_scope(detail):return None
        atoms=_owned(detail)
        if not _one(atoms,'position_geometry','POSITION_RAW_GEOMETRY') or not _one(atoms,'position_original_role','POSITION_ORIGINAL_ROLE'):return None
        a=_one(atoms,'g12_approach','G12_APPROACH_GATE')
        q=_one(atoms,'g12_proximity_quality','G12_CLOSE_DISTANCE')
        p=detail['conditional_reference']['prospective_layout'];b=p['reference_buffer_basis']
        lo,hi=detail['layout_geometry_bounds'];close=detail['reference_current_close'];atr=b['atr_prior']
        if not (a and q and a.get('prospective_reference')==p and p.get('conditional_layout')==[lo,hi] and p.get('score_authority') is False and b['current_close']==close):return None
        row,=a['current_bar'];label,o,h,l,c=row
        o,h,l,c=map(float.fromhex,(o,h,l,c))
        if _stamp(label)!=_stamp(detail['current_market_label']) or c!=close or not all(isfinite(x)and x>0 for x in (o,h,l,c,lo,hi,atr)) or l>min(o,c) or h<max(o,c):return None
        # A missing percentage basis can be yield-based or legacy unknown;
        # never manufacture a percentage condition from such records.
        if q.get('distance_pct') is None:return None
        side=detail['direction'];r=proximity(lower=lo,upper=hi,role='support'if side=='long'else'resistance',price=c,low=l,high=h,atr=atr)
        if not r['approach'] or r['adverse_close'] or any(a['approach_gate'].get(k)!=r[k] for k in ('approach','adverse_close','current_bar_touches','percent_pass','atr_pass')):return None
        if q['bar_touches'] is not r['current_bar_touches'] or any(type(q.get(k))not in(int,float) or not isclose(q[k],r[k],rel_tol=1e-12,abs_tol=1e-12) for k in ('distance_pct','distance_atr')):return None
        # d/price*100 <= 5; invert using the directional near zone edge.
        pct=hi/.95 if side=='long' else lo/1.05
        atr_limit=hi+3*atr if side=='long' else max(0.,lo-3*atr)
        return {'scope':'CURRENT_FIXED_BOUNDS_AND_ATR_CLOSE_ONLY_OR_GATE',
                'percent_close_boundary':pct,'atr_close_boundary':atr_limit,
                'either_close_boundary':max(pct,atr_limit)if side=='long'else min(pct,atr_limit),
                'close_relation':'AT_OR_BELOW_BOUNDARY_NOT_ADVERSE'if side=='long'else'AT_OR_ABOVE_BOUNDARY_NOT_ADVERSE',
                'current_approach':True,'current_touches':r['current_bar_touches'],
                'future_projection_must_be_rechecked':detail.get('position_type') in ('trendline','channel'),
                'future_score_70_trigger_price':None,'score_authority':False,'actual_fill':None}
    except (TypeError,ValueError,KeyError,AttributeError,ArithmeticError):return None
