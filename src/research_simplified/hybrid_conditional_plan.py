"""Private current candidate plan diagnostics, not an order or formal target.

PA E5/E6/E7 price references reproduce the original frozen PA formulas from
the exact same-event B proof; E1 actual next quote and E2 missing verified
tick remain UNKNOWN. G observations retain stage-specific prerequisites.
Known local raw obstacles cannot substitute an effective global first barrier.
"""
from math import isfinite
from .hybrid_math import digest,_stamp

def _pos(x):return type(x) in (int,float) and isfinite(x) and x>0

def _owned(detail):
    o=detail.get('stage_proof_ownership')
    if not isinstance(o,dict)or o.get('schema')!='GDT_STAGE_PROOF_OWNERSHIP_V1' or o.get('candidate_id')!=detail.get('candidate_id')or o.get('snapshot_id')!=detail.get('snapshot_id')or o.get('ownership_sha256')!=digest({k:v for k,v in o.items()if k!='ownership_sha256'}):return {}
    atoms=o.get('atoms')
    if not isinstance(atoms,dict):return {}
    for ts in atoms.values():
        if not isinstance(ts,list)or any(t.get('subject')!=digest(t.get('subject_material'))or t.get('observation')!=digest(t.get('observation_material'))for t in ts):return {}
    return atoms

def _one(atoms,name,kind):
    x=[t for t in atoms.get(name,[])if t.get('kind')==kind]
    return x[0]['observation_material']['evidence']if len(x)==1 else None

def _risk(entries,stop,d):
    if not _pos(stop)or not entries or not all(_pos(x)for x in entries):return None
    r=[x-stop if d=='long'else stop-x for x in entries]
    return [min(r),max(r)]if all(v>0 and isfinite(v)for v in r)else None

def known_local_obstacle(*,rows,direction,entry,atr,excluded=None):
    """Inputs must come from the exact owner current independent role audit.

    Only verified raw geometry+anchor+role (horizontal star≥3), not arbitrary
    geometry. Every other method remains unresolved, even an empty verified
    subset. Returns nearest known local edge, not a target or RR.
    """
    if direction not in ('long','short')or not _pos(entry)or not _pos(atr):return None
    desired='resistance'if direction=='long'else'support';eligible=[];seen=set()
    for r in rows:
        key=r.get('identity')
        if key is None or key in seen:return None
        seen.add(key)
        if key==excluded or r.get('geometry')is not True or r.get('anchor')is not True or r.get('role_verified')is not True or r.get('role')!=desired or r.get('method')!='horizontal' or not _pos(r.get('stars'))or r['stars']<3:continue
        lo,hi=r.get('lower'),r.get('upper')
        if not _pos(lo)or not _pos(hi)or lo>hi:return None
        if (hi<entry if direction=='long'else lo>entry):continue
        edge=lo if direction=='long'else hi;distance=max(0.,edge-entry if direction=='long'else entry-edge)
        if distance<=4*atr:eligible.append((distance,edge))
    if not eligible:return {'status':'NO_KNOWN_LOCAL_VALID_RAW_OBSTACLE_WITHIN_4ATR','nearest_known_edge':None,'distance':None,'effective_target':None,'global_first_obstacle':None,'unreviewed_nearer_possible':True}
    smallest=min(x[0]for x in eligible);nearest=[x for x in eligible if x[0]==smallest]
    return {'status':'OVERLAPPING_KNOWN_LOCAL_OBSTACLE'if smallest==0 else 'TIED_KNOWN_LOCAL_OBSTACLES'if len(nearest)!=1 else 'NEAREST_KNOWN_LOCAL_VALID_RAW_OBSTACLE_ONLY',
        'nearest_known_edge':nearest[0][1]if smallest>0 and len(nearest)==1 else None,'distance':smallest,
        'effective_target':None,'global_first_obstacle':None,'unreviewed_nearer_possible':True}

def checked_local_obstacle(known, *, direction, entry):
    """Check the diagnostic against its current-close basis, not a planned fill.

    A matching known-only edge is still not a global first obstacle.  Never
    copy unrecognized payload fields or infer an executable target from it.
    """
    keys={'status','nearest_known_edge','distance','effective_target','global_first_obstacle','unreviewed_nearer_possible'}
    if (not isinstance(known,dict) or set(known)!=keys or direction not in ('long','short') or not _pos(entry)
        or known['effective_target'] is not None or known['global_first_obstacle'] is not None
        or known['unreviewed_nearer_possible'] is not True):return None
    status=known['status'];edge=known['nearest_known_edge'];distance=known['distance']
    if status=='NO_KNOWN_LOCAL_VALID_RAW_OBSTACLE_WITHIN_4ATR':
        valid=edge is None and distance is None
    elif status=='OVERLAPPING_KNOWN_LOCAL_OBSTACLE':
        valid=edge is None and type(distance) in (int,float) and distance==0
    elif status=='TIED_KNOWN_LOCAL_OBSTACLES':
        valid=edge is None and _pos(distance)
    elif status=='NEAREST_KNOWN_LOCAL_VALID_RAW_OBSTACLE_ONLY':
        valid=_pos(edge) and _pos(distance) and distance==(edge-entry if direction=='long'else entry-edge)
    else:valid=False
    return known.copy() if valid else None

def conditional_entry_edge_relation(*, known, plan, strategy, direction):
    """Compare a current *known subset* raw edge with conditional entry geometry.

    This is a crossing warning, not a forecast: the edge could evolve before
    any future entry, unreviewed nearer obstacles remain possible, and a
    directional edge gap is deliberately not converted to a target or RR.
    """
    if (not isinstance(known,dict) or known.get('status')!='NEAREST_KNOWN_LOCAL_VALID_RAW_OBSTACLE_ONLY'
        or known.get('effective_target') is not None or known.get('global_first_obstacle') is not None
        or known.get('unreviewed_nearer_possible') is not True or not _pos(known.get('nearest_known_edge'))
        or direction not in ('long','short')):return None
    edge=known['nearest_known_edge'];stop=plan.get('conditional_model_protection')
    def relation(price):
        space=edge-price if direction=='long'else price-edge
        return 'KNOWN_RAW_EDGE_AHEAD' if space>0 else 'KNOWN_RAW_EDGE_AT_ENTRY'if space==0 else'KNOWN_RAW_EDGE_BEHIND'
    if strategy=='PA':
        paths=plan.get('reference_entry_paths')or []
        if not paths or len({x.get('path')for x in paths})!=len(paths):return None
        items={}
        for p in paths:
            price=p.get('reference_price');r=_risk([price],stop,direction)
            if (p.get('path')not in ('E5','E6','E7') or p.get('condition')!='FUTURE_LIMIT_TOUCH_AFTER_SIGNAL_CLOSE'
                or p.get('actual_fill') is not None or r is None or p.get('conditional_risk_distance')!=r[0]):return None
            items[p['path']]=relation(price)
        basis='FROZEN_PA_DISCRETE_FUTURE_LIMIT_REFERENCES_ONLY'
    elif strategy in ('G5','G6'):
        zone=plan.get('observation_zone')
        if not isinstance(zone,(tuple,list)) or len(zone)!=2 or not all(_pos(x)for x in zone)or zone[0]>zone[1]:return None
        r=_risk(zone,stop,direction)
        if r is None or r!=plan.get('conditional_risk_distance_range'):return None
        items={'lower_zone_boundary':relation(zone[0]),'upper_zone_boundary':relation(zone[1])}
        basis='EARLY_G_OBSERVATION_ZONE_BOUNDARIES_NOT_ENTRY_QUOTES'
    else:return None
    return {'scope':'CURRENT_KNOWN_RAW_EDGE_VS_CONDITIONAL_GEOMETRY_ONLY','entry_basis':basis,'relations':items,
            'future_edge_stability':'UNKNOWN','unreviewed_nearer_possible':True,'actual_fill':None,
            'effective_target':None,'reference_RR':None,'formal_trade_eligible':None,'score_authority':False}

def _seal(out):
    """Seal even explicitly UNKNOWN plans; a digest is not proof of validity."""
    return {**out,'plan_sha256':digest(out)}

def build(detail):
    """Pure same-detail postprocessing; does not acquire or analyze bars."""
    out={'schema':'GDT_PRIVATE_CONDITIONAL_PLAN_V1','publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED',
        'candidate_id':detail.get('candidate_id'),'snapshot_id':detail.get('snapshot_id'),'reference_entry_paths':[],
        'observation_zone':None,'trigger_condition':None,'invalidation_condition':None,'conditional_model_protection':None,
        'conditional_risk_distance_range':None,'provisional_watch_boundary':None,'provisional_watch_distance_range':None,
        'known_local_obstacle':None,'effective_target':None,'reference_RR':None,'net_RR':None,
        'actual_entry':None,'actual_stop':None,'score_authority':False,'formal_trade_eligible':None,'actual_order':False,
        'reason':'SAME_EVENT_OWNERSHIP_OR_LAYOUT_UNPROVED'}
    if detail.get('publication')!='BLOCKED_PRIVATE_ONLY' or detail.get('M5')!='LOCKED' or detail.get('actual_order')is not False:return _seal(out)
    atoms=_owned(detail);strategy=detail.get('strategy');d=detail.get('direction')
    if d not in ('long','short')or not _one(atoms,'position_geometry','POSITION_RAW_GEOMETRY') or not _one(atoms,'position_original_role','POSITION_ORIGINAL_ROLE'):return _seal(out)
    bounds=detail.get('layout_geometry_bounds')
    if not isinstance(bounds,(list,tuple))or len(bounds)!=2 or not all(_pos(v)for v in bounds)or bounds[0]>bounds[1]:return _seal(out)
    out['observation_zone']=list(bounds)
    ref=detail.get('conditional_reference')or{}
    # This diagnostic is known-only from current exact owner, not a full
    # obstacle scope receipt; it may not be used as a target or score atom.
    nested=ref.get('nearest_known_local_obstacle'); direct=detail.get('nearest_known_local_obstacle')
    # Do not pick one of two contradictory representations. Nested evidence
    # must retain the explicit conditional reference scope and close basis.
    if nested is not None and (ref.get('scope')!='PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY'
        or ref.get('score_authority') is not False or ref.get('reference_current_close')!=detail.get('reference_current_close')):
        known=None
    elif nested is not None and direct is not None and nested!=direct:known=None
    else:known=nested if nested is not None else direct
    out['known_local_obstacle']=checked_local_obstacle(known,direction=d,entry=detail.get('reference_current_close'))
    stop=detail.get('conditional_model_protection')
    if strategy=='PA':
        p=_one(atoms,'pa_standard_shape','PA_STANDARD_PATTERN');prot=_one(atoms,'protection_valid','CONDITIONAL_PA_PROTECTION')
        if not p:return _seal(out)
        out.update(trigger_condition='WAIT_FOR_POST_SIGNAL_QUOTE_OR_FROZEN_PA_LIMIT_PATH; NO_FILL_ASSUMED',
                   invalidation_condition='ADVERSE_STRUCTURE_CLOSE_OR_CONDITIONAL_PROTECTION_TOUCH; PATH_LIFECYCLE_UNPROVED')
        if not prot or prot.get('nominal_protection_valid')is not True or prot.get('conditional_model_protection')!=stop or not _pos(stop):return _seal({**out,'reason':'PA_PATTERN_PROVED_PROTECTION_UNPROVED'})
        try:
            bars=p['bars'];hi=max(float.fromhex(x[2])for x in bars);lo=min(float.fromhex(x[3])for x in bars)
            if len(bars)not in (1,2)or _stamp(bars[-1][0])!=_stamp(detail['B_nominal_observation'])or not 0<lo<hi:raise ValueError()
        except (ValueError,TypeError,IndexError,KeyError):return _seal(out)
        out['conditional_model_protection']=stop;paths=[]
        # Distinct exact discrete PA paths, never an arbitrary fill interval.
        for name,ratio in (('E5',.382),('E6',.5),('E7',.618)):
            price=hi-ratio*(hi-lo)if d=='long'else lo+ratio*(hi-lo)
            risk=_risk([price],stop,d)
            if risk is not None:paths.append({'path':name,'condition':'FUTURE_LIMIT_TOUCH_AFTER_SIGNAL_CLOSE','reference_price':price,'conditional_risk_distance':risk[0],'actual_fill':None})
        out['reference_entry_paths']=paths;out['conditional_risk_distance_range']=_risk([x['reference_price']for x in paths],stop,d)
        out['reason']='PA_FROZEN_LIMIT_REFERENCE_PATHS_ONLY_GLOBAL_TARGET_COST_AND_FILL_UNPROVED'
    elif strategy in ('G1','G2'):
        if not _one(atoms,'g12_approach','G12_APPROACH_GATE'):return _seal(out)
        out.update(trigger_condition='WAIT_FOR_ORIGINAL_G12_P_S_AND_HALF_BODY_CONFIRMATION',
                   invalidation_condition='ADVERSE_CLOSE_BEYOND_ORIGINAL_ZONE_PROTECTION_SIDE; ACTUAL_SIGNAL_STOP_UNKNOWN')
        p=ref.get('prospective_layout')or{};v=p.get('provisional_buffered_boundary')
        if p.get('scope')=='G12_PROSPECTIVE_GEOMETRIC_BOUNDARY_ONLY'and p.get('conditional_layout')==list(bounds)and p.get('score_authority')is False and p.get('actual_trigger_protection')is None:
            out['provisional_watch_boundary']=v if _pos(v)else None;out['provisional_watch_distance_range']=_risk(bounds,v,d)
        out['reason']='G12_WATCH_ZONE_ONLY_NO_FUTURE_TRIGGER_OR_FROZEN_STOP'
    elif strategy in ('G3','G4','G5','G6'):
        b=_one(atoms,'breakout_valid','G_BREAKOUT_B')
        if not b:return _seal(out)
        c=_one(atoms,'c_first_independent_retest','G_FIRST_RETEST_C')
        early=strategy in ('G5','G6')
        if early and detail.get('C_nominal_observation')is not None or not early and not c:return _seal(out)
        out.update(trigger_condition='WAIT_FIRST_INDEPENDENT_STANDARD_RETEST_AND_CONFIRMATION'if early else 'FIRST_STANDARD_RETEST_OBSERVED; WAIT_LEGAL_POST_CONFIRMATION_QUOTE',
                   invalidation_condition='FROZEN_B_MODEL_PROTECTION_TOUCH_OR_REVERSE_CLOSE; NO_WIDENING')
        pr=_one(atoms,'protection_valid','CONDITIONAL_G_BREAKOUT_PROTECTION')
        if pr and pr.get('frozen_model_stop')==stop and _pos(stop):
            out['conditional_model_protection']=stop
            if early:out['conditional_risk_distance_range']=_risk(bounds,stop,d)
        out['reason']='G_EARLY_ZONE_SCENARIO_ONLY_NO_RETEST_OR_FILL'if early else'G_CONFIRMED_MODEL_PROTECTION_ONLY_NEXT_QUOTE_AND_GLOBAL_TARGET_UNKNOWN'
    relation=conditional_entry_edge_relation(known=out['known_local_obstacle'],plan=out,strategy=strategy,direction=d)
    # Existing UNKNOWN plans retain their exact prior shape; only verified
    # conditional comparison receives the optional diagnostic.
    if relation is not None:out['conditional_entry_edge_relation']=relation
    return _seal(out)
