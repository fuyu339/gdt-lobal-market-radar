"""Private current candidate plan diagnostics, not an order or formal target.

PA E5/E6/E7 and conditional E2 references reproduce frozen arithmetic from
the exact same-event B proof; E1 actual next quote remains UNKNOWN. G observations retain stage-specific prerequisites.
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
        if distance<=4*atr:eligible.append((distance,edge,key,lo,hi))
    if not eligible:return {'status':'NO_KNOWN_LOCAL_VALID_RAW_OBSTACLE_WITHIN_4ATR','nearest_known_edge':None,'distance':None,'effective_target':None,'global_first_obstacle':None,'unreviewed_nearer_possible':True}
    smallest=min(x[0]for x in eligible);nearest=[x for x in eligible if x[0]==smallest]
    out={'status':'OVERLAPPING_KNOWN_LOCAL_OBSTACLE'if smallest==0 else 'TIED_KNOWN_LOCAL_OBSTACLES'if len(nearest)!=1 else 'NEAREST_KNOWN_LOCAL_VALID_RAW_OBSTACLE_ONLY',
        'nearest_known_edge':nearest[0][1]if smallest>0 and len(nearest)==1 else None,'distance':smallest,
        'effective_target':None,'global_first_obstacle':None,'unreviewed_nearer_possible':True}
    # Preserve source IDs and exact bounds for all observed close overlaps.
    # Still no target here. A separate independent retained-role inventory
    # must match every member before entry-specific geometry may be resolved.
    if smallest==0 and all(isinstance(x[2],str) and x[2] for x in nearest):
        out['overlap_members']=[{'zone_id':k,'bounds':[lo,hi]} for _,_,k,lo,hi in sorted(nearest,key=lambda x:x[2])]
    return out

def checked_local_obstacle(known, *, direction, entry):
    """Check the diagnostic against its current-close basis, not a planned fill.

    A matching known-only edge is still not a global first obstacle.  Never
    copy unrecognized payload fields or infer an executable target from it.
    """
    keys={'status','nearest_known_edge','distance','effective_target','global_first_obstacle','unreviewed_nearer_possible'}
    if (not isinstance(known,dict) or set(known) not in (keys,keys|{'overlap_members'}) or direction not in ('long','short') or not _pos(entry)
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
    if 'overlap_members' in known:
        rows=known['overlap_members']
        if (status!='OVERLAPPING_KNOWN_LOCAL_OBSTACLE' or not isinstance(rows,list) or not rows
            or any(not isinstance(r,dict) or set(r)!={'zone_id','bounds'} or not isinstance(r['zone_id'],str) or not r['zone_id']
                or not isinstance(r['bounds'],list) or len(r['bounds'])!=2 or not all(_pos(x)for x in r['bounds'])
                or not r['bounds'][0]<=entry<=r['bounds'][1] for r in rows)
            or [r['zone_id']for r in rows]!=sorted(set(r['zone_id']for r in rows))):return None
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
            if (p.get('path')not in ('E2','E5','E6','E7') or p.get('condition')!=('FUTURE_BREAKOUT_TOUCH_AFTER_SIGNAL_CLOSE'if p.get('path')=='E2'else'FUTURE_LIMIT_TOUCH_AFTER_SIGNAL_CLOSE')
                or p.get('actual_fill') is not None or r is None or p.get('conditional_risk_distance')!=r[0]):return None
            items[p['path']]=relation(price)
        basis='FROZEN_PA_DISCRETE_FUTURE_LIMIT_AND_BREAKOUT_REFERENCES_ONLY' if 'E2'in items else 'FROZEN_PA_DISCRETE_FUTURE_LIMIT_REFERENCES_ONLY'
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

def _pa_local_target_scenarios(out,proof,direction):
    # Target/stop and gross reward-to-risk are calculated, not inferred from
    # scores. The current known raw edge may not be the effective first
    # obstacle for a future entry, so these are explicitly conditional
    # local-only scenarios, never the candidate's actual reference_RR.
    from src.production.costs import gross_rr
    edge=out['known_local_obstacle'];basis=proof.get('conditional_target_buffer_basis')
    if (not isinstance(edge,dict) or edge.get('status')!='NEAREST_KNOWN_LOCAL_VALID_RAW_OBSTACLE_ONLY'
        or not isinstance(basis,dict) or set(basis)!={'tick_size','atr_prior','target_buffer'}
        or not all(_pos(v)for v in basis.values())
        or basis['target_buffer']!=max(basis['tick_size'],.05*basis['atr_prior'])):return []
    near=edge['nearest_known_edge'];stop=out['conditional_model_protection'];sign=1 if direction=='long'else -1
    target=near-sign*basis['target_buffer']
    scenarios=[]
    for path in out['reference_entry_paths']:
        price=path['reference_price'];dis=sign*(near-price)
        # Re-evaluate each hypothetical entry against the original 4ATR
        # window and adverse risk. No search past the current known edge.
        if not 0<dis<=4*basis['atr_prior']:continue
        rr=gross_rr(price,stop,target,direction)
        if rr is None:continue
        scenarios.append({'path':path['path'],'reference_entry':price,'conditional_protection':stop,
            'risk_distance':path['conditional_risk_distance'],'known_subset_buffered_target':target,
            'reward_distance':sign*(target-price),'gross_scenario_RR':rr,'net_RR':None,
            'scope':'KNOWN_CURRENT_LOCAL_EDGE_IF_RETAINED_NOT_EFFECTIVE_FIRST_OBSTACLE',
            'future_fill':None,'cost_status':'UNKNOWN','global_first_obstacle':None,'score_authority':False})
    return scenarios

def _pa_e4_reference(detail,out,atoms,prot,high,low,direction):
    """Frozen E4 zone-buffer protection: independent conditional alternative.

    This narrow exact-horizontal lane retains the E4 stop separately from E2
    and never counts a second opportunity. Future execution and effective
    obstacle/cost proof are not supplied by the current known raw edge.
    """
    from src.production.g import buffers
    from src.production.costs import gross_rr
    if (detail.get('position_type')!='horizontal' or detail.get('origin_period')!=detail.get('execution_period')
        or detail.get('current_role_verified') is not True or detail.get('original_role')!=('support'if direction=='long'else'resistance')
        or prot!=detail.get('conditional_reference') or prot.get('nominal_protection_valid') is not True
        or prot.get('tick_basis') not in ('OWNER_VERIFIED_TICK','EXPLICIT_CONDITIONAL_TICK')):return None
    geometry=_one(atoms,'position_geometry','POSITION_RAW_GEOMETRY') or {}
    original=_one(atoms,'position_original_role','POSITION_ORIGINAL_ROLE') or {}
    key=geometry.get('exact_origin_geometry');basis=prot.get('conditional_target_buffer_basis')
    if not (isinstance(key,(tuple,list)) and len(key)==7 and key[0]==detail['origin_period']
        and key[3]==detail['original_role']==original.get('role') and isinstance(basis,dict)
        and set(basis)=={'tick_size','atr_prior','target_buffer'} and all(_pos(x)for x in basis.values())):return None
    try:
        lo,hi=map(float.fromhex,key[-2:]);sign=1 if direction=='long'else -1
        if [lo,hi]!=out['observation_zone']:return None
        _,sb,tb=buffers(detail['instrument_id'],detail['execution_period'],basis['tick_size'],basis['atr_prior'])
        if tb!=basis['target_buffer']:return None
        zone_edge=lo if sign==1 else hi
        extreme=low if sign==1 else high
        model_edge=min(zone_edge,extreme) if sign==1 else max(zone_edge,extreme)
        model_stop=model_edge-sign*sb
        if (model_stop!=out['conditional_model_protection'] or prot['conditional_model_protection']!=model_stop):return None
        # § frozen E4: the buffered zone stop must cover the signal extent.
        stop=zone_edge-sign*sb
        if not (0<stop<=low if sign==1 else stop>=high>0):return None
        entry=high+basis['tick_size'] if sign==1 else low-basis['tick_size']
        risk=_risk([entry],stop,direction)
        if risk is None:return None
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,ArithmeticError):return None
    result={'path':'E4','scope':'CURRENT_EXACT_HORIZONTAL_E4_ZONE_STOP_CONDITIONAL_ONLY',
        'reference_entry':entry,'reference_stop':stop,'risk_distance':risk[0],
        'condition':'FUTURE_BREAKOUT_TOUCH_AFTER_SIGNAL_CLOSE; ZONE_STOP_COVERS_SIGNAL_EXTREME',
        'same_geometry_as_E2':stop==model_stop,'actual_fill':None,'actual_order':False,
        'global_first_obstacle':None,'effective_target':None,'net_RR':None,'score_authority':False,
        'known_subset_buffered_target':None,'gross_scenario_RR':None}
    known=out.get('known_local_obstacle')
    if isinstance(known,dict) and known.get('status')=='NEAREST_KNOWN_LOCAL_VALID_RAW_OBSTACLE_ONLY':
        edge=known['nearest_known_edge'];distance=sign*(edge-entry)
        if 0<distance<=4*basis['atr_prior']:
            target=edge-sign*tb;rr=gross_rr(entry,stop,target,direction)
            if rr is not None:result.update(known_subset_buffered_target=target,gross_scenario_RR=rr)
    return result


def _pa_oco_observations(out):
    """Frozen §21.6 E8 pairs; observe alternatives, never select/trigger/order.

    Risk range is over mutually exclusive conditional reference entries,
    not simultaneous exposure or a realised fill. Local gross range exists
    only when both constituent scenarios have a known buffered raw edge.
    """
    paths={p['path']:p for p in out['reference_entry_paths']}
    if 'E2' not in paths:return []
    scenarios={p['path']:p for p in out.get('conditional_local_target_scenarios',[])}
    pairs=[]
    for name in ('E5','E6','E7'):
        if name not in paths:continue
        a,b=paths['E2'],paths[name]
        aa,bb=scenarios.get('E2'),scenarios.get(name)
        local=None
        if aa is not None and bb is not None:
            local=sorted([aa['gross_scenario_RR'],bb['gross_scenario_RR']])
        pairs.append({'path':'E8_'+name,'constituent_paths':['E2',name],
            'conditional_entry_references':[a['reference_price'],b['reference_price']],
            'conditional_model_protection':out['conditional_model_protection'],
            'exclusive_reference_risk_range':sorted([a['conditional_risk_distance'],b['conditional_risk_distance']]),
            'conditional_local_gross_RR_range':local,
            'scope':'HYPOTHETICAL_OCO_OBSERVATION_ONLY_NOT_ADDITIONAL_ENTRY',
            'condition':'FIRST_PROVED_TRIGGER_CANCEL_OTHER; SAME_BAR_ORDER_UNKNOWN',
            'first_trigger':None,'actual_fill':None,'actual_order':False,
            'effective_target':None,'net_RR':None,'score_authority':False,
            'formal_trade_eligible':None})
    return pairs

def _g12_origin_scope(detail):
    """Permit a higher horizontal A only with the new exact owner receipt."""
    if detail.get('execution_period')!='D1':return False
    if detail.get('origin_period')=='D1':return True
    if detail.get('origin_period') not in ('W1','MN'):return False
    r=detail.get('higher_g12_role_receipt') or {};a=r.get('evidence_A')or{}
    try:
        own=_one(_owned(detail),'position_original_role','POSITION_ORIGINAL_ROLE')
        return (r.get('schema') in ('GDT_HIGHER_G12_CONDITIONAL_V1','GDT_W1_DYNAMIC_G12_CONDITIONAL_V1')
            and (r.get('schema')=='GDT_HIGHER_G12_CONDITIONAL_V1' or (detail.get('lane')=='SYNTHETIC_ONLY' and detail.get('position_type') in ('trendline','channel') and detail.get('projection_model')==a.get('model') and detail.get('projection_at')==a.get('projection_at')))
            and r.get('receipt_sha256')==digest({k:v for k,v in r.items()if k!='receipt_sha256'})
            and r.get('candidate_id')==detail['candidate_id'] and r.get('snapshot_id')==detail['snapshot_id']
            and r.get('structure_id')==detail['structure_id'] and r.get('strategy')==detail['strategy']
            and r.get('direction')==detail['direction'] and r.get('market_label')==detail['current_market_label']
            and r.get('origin_period')==a['period']==detail['origin_period'] and r.get('observation_period')=='D1'
            and r.get('M5')=='LOCKED' and r.get('publication')=='BLOCKED_PRIVATE_ONLY'
            and r.get('synthetic') is (detail['lane']=='SYNTHETIC_ONLY')
            and a.get('kind')==detail['original_role'] and a.get('bounds')==detail['layout_geometry_bounds']
            and own is not None and own==a['exact_role_evidence']
            and r['reference_layout']==detail['conditional_reference']['prospective_layout']
            and r['evidence_B']['approach'] is True and r['evidence_B']['adverse_close'] is False
            and r.get('score_authority') is False and r.get('formal') is None)
    except (ValueError,TypeError,KeyError,AttributeError):return False

def _g12_current_watch_replay(detail,approach,p,bounds,direction):
    """Refuse an adverse or malformed observed bar before any provisional
    path, even if its retained geometry and approach flags were resealed.
    The existing generic arithmetic-only fixtures have no market reference.
    A current owner or full priced provisional reference must prove this
    current bar, scope and buffer arithmetic; this grants no signal or score.
    """
    from src.production.g import buffers
    try:
        if (detail['strategy'],direction) not in (('G1','long'),('G2','short')):return False
        # A registered source-produced watch must satisfy the same original
        # current-ATR/percent/touch approach predicate as the score gate.
        # The prior ATR below belongs to the stop buffer, not this predicate.
        # Legacy arithmetic-only fixtures have no registered product lane.
        if detail.get('lane') in ('PRIVATE_CURRENT_PRODUCT','PRIVATE_CONDITIONAL_DEVELOPMENT','SYNTHETIC_ONLY') or any(k in approach for k in ('proximity_ATR','current_bar_closed','projected_bounds')):
            from .hybrid_stage_score_v12 import _g12_approach_replay
            atoms=_owned(detail)
            _g12_approach_replay(detail,atoms.get('g12_approach',[]),atoms.get('g12_proximity_quality',[]))
        role='support' if direction=='long' else 'resistance'
        if detail.get('original_role',role)!=role:return False
        ref=detail['conditional_reference'];q=p['reference_buffer_basis']
        if (ref.get('scope')!='PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY'
            or ref.get('score_authority') is not False or approach.get('prospective_reference')!=p
            or set(q)!={'tick_size','atr_prior','stop_buffer','target_buffer','current_close'}
            or not all(_pos(v) for v in q.values())
            or p.get('prospective_tick_basis') not in ('OWNER_VERIFIED_TICK','EXPLICIT_CONDITIONAL_TICK')):return False
        row,=approach['current_bar'];label,o,h,l,c=row
        o,h,l,c=map(float.fromhex,(o,h,l,c))
        if (_stamp(label)!=_stamp(detail['current_market_label']) or
            not c==q['current_close']==detail['reference_current_close']==ref['reference_current_close']
            or not all(_pos(v) for v in (o,h,l,c)) or l>min(o,c) or h<max(o,c)):return False
        lo,hi=bounds
        adverse=c<lo if direction=='long' else c>hi
        touch=l<=hi and h>=lo;gate=approach['approach_gate']
        if (adverse or gate.get('approach') is not True or gate.get('adverse_close') is not False
            or ('current_bar_touches' in gate and gate['current_bar_touches'] is not touch)):return False
        _,sb,tb=buffers(detail['instrument_id'],'D1',q['tick_size'],q['atr_prior'])
        sign=1 if direction=='long'else -1
        stop=bounds[0 if sign==1 else 1]-sign*sb
        return q['stop_buffer']==sb and q['target_buffer']==tb and p['provisional_buffered_boundary']==stop and _risk(bounds,stop,direction) is not None
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError):return False


def _g12_reference_scenarios(detail,out,approach,p,direction):
    """Early G12 reference layout; never a formal target, order or score."""
    from src.production.g import buffers
    from src.production.costs import gross_rr
    if (approach.get('prospective_reference')!=p
        or approach.get('known_local_obstacle')!=out.get('known_local_obstacle')
        or approach.get('approach_gate',{}).get('approach')is not True
        or approach.get('approach_gate',{}).get('adverse_close')is not False
        or not _g12_origin_scope(detail)
        or p.get('prospective_tick_basis') not in ('OWNER_VERIFIED_TICK','EXPLICIT_CONDITIONAL_TICK')):return []
    q=p.get('reference_buffer_basis')
    if not isinstance(q,dict) or set(q)!={'tick_size','atr_prior','stop_buffer','target_buffer','current_close'} or not all(_pos(v)for v in q.values()):return []
    try:
        bar=approach['current_bar']
        if (len(bar)!=1 or _stamp(bar[0][0])!=_stamp(detail['current_market_label'])
            or float.fromhex(bar[0][4])!=q['current_close'] or q['current_close']!=detail.get('reference_current_close')):return []
        _,stop_buf,target_buf=buffers(detail['instrument_id'],'D1',q['tick_size'],q['atr_prior'])
    except (TypeError,ValueError,KeyError,IndexError,AttributeError):return []
    if (q['stop_buffer']!=stop_buf or q['target_buffer']!=target_buf):return []
    sign=1 if direction=='long'else -1
    bounds=out['observation_zone'];stop=bounds[0 if sign==1 else 1]-sign*stop_buf
    if stop!=out['provisional_watch_boundary'] or not _risk(bounds,stop,direction):return []
    edge=out.get('known_local_obstacle')
    if not isinstance(edge,dict)or edge.get('status')!='NEAREST_KNOWN_LOCAL_VALID_RAW_OBSTACLE_ONLY':return []
    near=edge['nearest_known_edge'];target=near-sign*target_buf;result=[]
    for path in out.get('provisional_watch_paths',[]):
        entry=path['reference_price']
        if not 0<sign*(near-entry)<=4*q['atr_prior']:continue
        rr=gross_rr(entry,stop,target,direction)
        if rr is None:continue
        result.append({'path':path['path'],'reference_entry':entry,'provisional_reference_stop':stop,
            'risk_distance':sign*(entry-stop),'known_subset_buffered_target':target,'reward_distance':sign*(target-entry),
            'gross_reference_RR':rr,'net_RR':None,'actual_stop':None,'actual_fill':None,'global_first_obstacle':None,
            'scope':'EARLY_G12_REFERENCE_ONLY_KNOWN_LOCAL_EDGE_NOT_EFFECTIVE_FIRST_OBSTACLE',
            'trigger_confirmation_required_for_formal':True,'score_authority':False})
    return result

def _g_layout_paths(detail,out,b,c,pr,direction):
    """Current-price watch zone using the exact frozen B protection.

    C/D describe distinct observed lifecycle stages. Boundaries are not
    proposed fills; dynamic projections must be recalculated at future
    contact. Never resurrect a second contact already observed.
    """
    from src.production.g import buffers
    q=pr.get('layout_basis')
    if not isinstance(q,dict) or set(q)!={'current_bounds','breakout_bounds','tick_size','atr_prior',
        'target_buffer','stop_buffer','projection_kind','B_label','C_label','D_label'}:return []
    if (q['current_bounds']!=out['observation_zone'] or q['breakout_bounds']!=b.get('breakout_boundary')
        or q['atr_prior']!=b.get('prior_ATR') or q['stop_buffer']!=b.get('original_buffer')
        or q['projection_kind'] not in ('DYNAMIC_CURRENT_ONLY','STATIC_ORIGINAL_ZONE')
        or q['B_label']!=detail.get('B_nominal_observation') or q['C_label']!=detail.get('C_nominal_observation')
        or q['D_label']!=detail.get('D_nominal_observation') or q['D_label'] is not None
        or pr.get('evaluation_clock')!=detail.get('current_market_label')
        or pr.get('current_close')!=detail.get('reference_current_close')
        or detail.get('execution_period') not in ('D1','H4')
        or not isinstance(detail.get('instrument_id'),str) or not detail['instrument_id']
        or not all(_pos(q[x])for x in ('tick_size','atr_prior','stop_buffer','target_buffer'))):return []
    if q['projection_kind']=='STATIC_ORIGINAL_ZONE' and q['current_bounds']!=q['breakout_bounds']:return []
    if q['projection_kind']=='DYNAMIC_CURRENT_ONLY' and detail.get('position_type') not in ('trendline','channel'):return []
    if (not isinstance(q['breakout_bounds'],list) or len(q['breakout_bounds'])!=2
        or not all(_pos(v)for v in q['breakout_bounds']) or q['breakout_bounds'][0]>q['breakout_bounds'][1]):return []
    early=detail['strategy']in ('G5','G6')
    if (early and (q['C_label'] is not None or pr.get('post_breakout_status')!='OBSERVE')
        or not early and (not c or q['C_label'] is None or pr.get('post_breakout_status')!='ACTIVE')):return []
    try:
        if (_stamp(b['breakout_bar'][0][0])!=_stamp(q['B_label']) or _stamp(q['B_label'])>_stamp(pr['evaluation_clock'])
            or (not early and (_stamp(c['first_retest_bar'][0][0])!=_stamp(q['C_label']) or not _stamp(q['B_label'])<_stamp(q['C_label'])<=_stamp(pr['evaluation_clock'])))):return []
    except (TypeError,ValueError,KeyError,IndexError):return []
    _,stop_buffer,target_buffer=buffers(detail['instrument_id'],detail['execution_period'],q['tick_size'],q['atr_prior'])
    if (q['stop_buffer']!=stop_buffer or q['target_buffer']!=target_buffer):return []
    bounds=q['current_bounds'];sign=1 if direction=='long' else -1
    stop=q['breakout_bounds'][0 if sign==1 else 1]-sign*stop_buffer
    if stop!=out['conditional_model_protection'] or not _risk(bounds,stop,direction):return []
    condition='FUTURE_FIRST_RETEST_C_AND_CONFIRMATION'if early else'FUTURE_SEPARATE_SECOND_RETEST_D_AND_CONFIRMATION'
    points=[('ZONE_POINT',bounds[0])] if bounds[0]==bounds[1] else list(zip(('ZONE_LOWER','ZONE_UPPER'),bounds))
    return [{'path':label,'condition':condition,'reference_price':price,
             'conditional_risk_distance':sign*(price-stop),'actual_fill':None,
             'projection_basis':q['projection_kind'],'future_projection_must_be_rechecked':q['projection_kind']=='DYNAMIC_CURRENT_ONLY'}
             for label,price in points]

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
        # The canonical current-owner reference must satisfy exactly the
        # same frozen arithmetic proof as the positive protection score.
        # Hash-consistent but tighter invented stops previously survived
        # here even when the score gate rejected them, inflating path RR.
        # Generic non-owner arithmetic fixtures are not product candidates.
        if (detail.get('lane') in ('PRIVATE_CURRENT_PRODUCT','PRIVATE_CONDITIONAL_DEVELOPMENT')
            or ref.get('scope')=='PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY'
            or prot.get('scope')=='PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY'):
            from .hybrid_stage_score_v12 import _pa_protection_replay
            try:_pa_protection_replay(detail,atoms.get('protection_valid',[]),atoms.get('pa_standard_shape',[]))
            except (ValueError,TypeError,KeyError,IndexError,AttributeError,ArithmeticError):
                return _seal({**out,'reason':'PA_FROZEN_PROTECTION_REPLAY_UNPROVED'})
        out['conditional_model_protection']=stop;paths=[]
        # Distinct exact discrete PA paths, never an arbitrary fill interval.
        for name,ratio in (('E5',.382),('E6',.5),('E7',.618)):
            price=hi-ratio*(hi-lo)if d=='long'else lo+ratio*(hi-lo)
            risk=_risk([price],stop,d)
            if risk is not None:paths.append({'path':name,'condition':'FUTURE_LIMIT_TOUCH_AFTER_SIGNAL_CLOSE','reference_price':price,'conditional_risk_distance':risk[0],'actual_fill':None})
        # E2 uses the same frozen signal extrema and explicit, same-event
        # tick basis. It is a future breakout reference, not a broker quote.
        basis=prot.get('conditional_target_buffer_basis')
        if (prot==detail.get('conditional_reference')
            and prot.get('tick_basis') in ('OWNER_VERIFIED_TICK','EXPLICIT_CONDITIONAL_TICK')
            and isinstance(basis,dict) and set(basis)=={'tick_size','atr_prior','target_buffer'}
            and all(_pos(v)for v in basis.values())
            and basis['target_buffer']==max(basis['tick_size'],.05*basis['atr_prior'])):
            price=hi+basis['tick_size'] if d=='long'else lo-basis['tick_size']
            risk=_risk([price],stop,d)
            if risk is not None:paths.append({'path':'E2','condition':'FUTURE_BREAKOUT_TOUCH_AFTER_SIGNAL_CLOSE',
                'reference_price':price,'conditional_risk_distance':risk[0],'actual_fill':None,
                'tick_basis':prot['tick_basis']})
        out['reference_entry_paths']=paths;out['conditional_risk_distance_range']=_risk([x['reference_price']for x in paths],stop,d)
        out['reason']='PA_FROZEN_LIMIT_AND_BREAKOUT_REFERENCE_PATHS_ONLY_GLOBAL_TARGET_COST_AND_FILL_UNPROVED' if any(v['path']=='E2'for v in paths) else 'PA_FROZEN_LIMIT_REFERENCE_PATHS_ONLY_GLOBAL_TARGET_COST_AND_FILL_UNPROVED'
        # Protection proof comes from the same owner atom. Require exact
        # retained reference parity before accepting its buffer inputs.
        if prot==detail.get('conditional_reference'):
            scenarios=_pa_local_target_scenarios(out,prot,d)
            if scenarios:out['conditional_local_target_scenarios']=scenarios
        e4=_pa_e4_reference(detail,out,atoms,prot,hi,lo,d)
        if e4 is not None:out['conditional_pa_e4_reference']=e4
        observations=_pa_oco_observations(out)
        if observations:out['conditional_pa_oco_observations']=observations
    elif strategy in ('G1','G2'):
        approach=_one(atoms,'g12_approach','G12_APPROACH_GATE')
        if not approach or not _g12_origin_scope(detail):return _seal(out)
        out.update(trigger_condition='EARLY_C_REFERENCE_LAYOUT_NO_REVERSAL_REQUIRED; FORMAL_CONFIRMATION_SEPARATE',
                   invalidation_condition='ADVERSE_CLOSE_BEYOND_ORIGINAL_ZONE_PROTECTION_SIDE; ACTUAL_SIGNAL_STOP_UNKNOWN')
        p=ref.get('prospective_layout')or{};v=p.get('provisional_buffered_boundary')
        if (detail.get('lane') in ('PRIVATE_CURRENT_PRODUCT','PRIVATE_CONDITIONAL_DEVELOPMENT')
            or 'reference_buffer_basis' in p or ref.get('scope')=='PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY'):
            if not _g12_current_watch_replay(detail,approach,p,bounds,d):
                return _seal({**out,'reason':'G12_CURRENT_WATCH_BAR_OR_BUFFER_UNPROVED'})
        if p.get('scope')=='G12_PROSPECTIVE_GEOMETRIC_BOUNDARY_ONLY'and p.get('conditional_layout')==list(bounds)and p.get('score_authority')is False and p.get('actual_trigger_protection')is None:
            out['provisional_watch_boundary']=v if _pos(v)else None;out['provisional_watch_distance_range']=_risk(bounds,v,d)
            if out['provisional_watch_distance_range'] is not None:
                points=[('ZONE_POINT',bounds[0])] if bounds[0]==bounds[1] else list(zip(('ZONE_LOWER','ZONE_UPPER'),bounds))
                out['provisional_watch_paths']=[{'path':label,'reference_price':price,'provisional_boundary':v,
                    'provisional_distance':abs(price-v),'condition':'FUTURE_C_ZONE_OBSERVATION_NOT_SIGNAL_OR_FILL',
                    'actual_stop':None,'actual_fill':None,'reference_RR':None}for label,price in points]
                if detail.get('position_type') in ('trendline','channel'):
                    out['trigger_condition']='RECHECK_DYNAMIC_PROJECTION_AT_FUTURE_C; EARLY_LAYOUT_NOT_SIGNAL_OR_FILL'
                    for path in out['provisional_watch_paths']:
                        path['condition']='CURRENT_PROJECTION_REFERENCE_ONLY_RECOMPUTE_AT_FUTURE_C'
                        path['future_projection_must_be_rechecked']=True
                scenarios=_g12_reference_scenarios(detail,out,approach,p,d)
                if scenarios:out['early_reference_target_scenarios']=scenarios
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
        # Production and exact new stage receipts must replay the complete
        # lifecycle BEFORE making even conditional entry/stop/RR references.
        # Do not let a separately rejected stage receipt still issue a plan.
        # Minimal arithmetic fixtures without phase receipts are not owners.
        if (detail.get('lane') in ('PRIVATE_CURRENT_PRODUCT','PRIVATE_CONDITIONAL_DEVELOPMENT')
            or 'conditional_g_stage_layout' in detail):
            from .hybrid_g_stage_layout import verify as verify_stage
            if not verify_stage(detail):
                return _seal({**out,'reason':'G_FROZEN_STAGE_PROTECTION_REPLAY_UNPROVED'})
        if pr and pr.get('frozen_model_stop')==stop and _pos(stop):
            out['conditional_model_protection']=stop
            if early:out['conditional_risk_distance_range']=_risk(bounds,stop,d)
            paths=_g_layout_paths(detail,out,b,c,pr,d)
            if paths:
                out['reference_entry_paths']=paths
                out['trigger_condition']=paths[0]['condition']+'; NO_FILL_ASSUMED'
                out['conditional_risk_distance_range']=_risk(bounds,stop,d)
                q=pr['layout_basis']
                # Reuse the exact price/space arithmetic, with stage-specific
                # B ATR and tick, not an observed future retest.
                scenarios=_pa_local_target_scenarios(out,{'conditional_target_buffer_basis':{
                    'tick_size':q['tick_size'],'atr_prior':q['atr_prior'],'target_buffer':q['target_buffer']}},d)
                if scenarios:out['conditional_local_target_scenarios']=scenarios
        out['reason']='G_EARLY_ZONE_SCENARIO_ONLY_NO_RETEST_OR_FILL'if early else'G_CONFIRMED_MODEL_PROTECTION_ONLY_NEXT_QUOTE_AND_GLOBAL_TARGET_UNKNOWN'
    relation=conditional_entry_edge_relation(known=out['known_local_obstacle'],plan=out,strategy=strategy,direction=d)
    # Existing UNKNOWN plans retain their exact prior shape; only verified
    # conditional comparison receives the optional diagnostic.
    if relation is not None:out['conditional_entry_edge_relation']=relation
    return _seal(out)
