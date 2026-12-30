"""Current owner seven-method obstacle evidence. Private diagnostics only.

Consumes same-frame cached raw geometry and independent role handoff already
produced during the scan. Distinguish full raw enumeration, positive current
role, auxiliary research role, unproved role and unmapped rolling identity.
No formal fusion/parent/rating certificate; local known edge is never a target.
"""
from collections import Counter
from math import isfinite
import pandas as pd
from .hybrid_math import digest,_stamp,_role_row
from src.production.structure.calculation import METHODS
from src.indicators import compute_indicators
from .hybrid_obstacle_corridor import audit as audit_corridor,make_graph,complete_geometry
from .hybrid_fibonacci_context import audit as audit_fibonacci_context

def _pos(v):return type(v)in(int,float)and isfinite(v)and v>0

def compile_inventory(cache,handoff,*,synthetic,nested_d1_context=None,v2_neutral_density=False,v2_role_conversion=False):
    from .hybrid_nonhorizontal_roles import ConditionalRole,_project_index,_proof
    from .hybrid_nonhorizontal_candidates import _proof_bound
    f=cache.frame;s=cache.scope;n=len(f);root,oracle,audits=cache.root(n-1);raw=root[0];stats=root[1]
    if (handoff.get('schema')!='GDT_PRIVATE_CURRENT_ROLE_PROOF_HANDOFF_V1' or handoff.get('M5')!='LOCKED' or handoff.get('publication')!='BLOCKED_PRIVATE_ONLY' or handoff.get('source_frame_sha256')!=s.frame_digest or handoff.get('proofs_sha256')!=digest(handoff.get('proofs')) or len(handoff['proofs'])!=handoff['proof_count']):
        raise ValueError('SEVEN_OBSTACLE_ROLE_HANDOFF')
    proofs=list(handoff['proofs'])
    nested_proved={}
    if nested_d1_context is not None:
        # Only an in-process exact child-grid audit may supply D1 dynamic
        # role proof. No caller-supplied serialized role digest is authority.
        from dataclasses import asdict
        from .hybrid_nested_d1_dynamic import Context
        if (synthetic is not True or type(nested_d1_context) is not Context
                or nested_d1_context.cache is not cache or s.timeframe!='D1'):
            raise PermissionError('SEVEN_OBSTACLE_NESTED_D1_SCOPE')
        for obj,receipt in nested_d1_context.at(n-1)[0]:
            if (receipt.get('lane')!='SYNTHETIC_ONLY' or receipt.get('actual_provider_verified') is not False
                or receipt.get('role_proof_id')!=obj.proof_id
                or receipt.get('receipt_sha256')!=digest({k:v for k,v in receipt.items() if k!='receipt_sha256'})):
                raise ValueError('SEVEN_OBSTACLE_NESTED_D1_RECEIPT')
            if obj.proof_id in nested_proved:raise ValueError('SEVEN_OBSTACLE_NESTED_D1_DUPLICATE')
            nested_proved[obj.proof_id]=obj
            proofs.append(asdict(obj))
    def key(method,zid,version,anchors):return(method,str(zid),str(version),tuple(anchors))
    raw_keys=Counter(key(r['method'],r['zone'].zone_id,r['zone'].zone_version,[_stamp(x)for x in r['zone'].anchor_dates])for r in raw)
    exact={key(r['method'],r['zone'].zone_id,r['zone'].zone_version,[_stamp(x)for x in r['zone'].anchor_dates]):r for r in raw if raw_keys[key(r['method'],r['zone'].zone_id,r['zone'].zone_version,[_stamp(x)for x in r['zone'].anchor_dates])]==1}
    known=[];mapped=set();role_proved=set();role_by_key={};aux=Counter();reasons=Counter();proof_keys=Counter()
    for p in proofs:
        k=key(p['method'],p['zone_id'],p['zone_version'],p['anchor_labels']);proof_keys[k]+=1
    for p in proofs:
        k=key(p['method'],p['zone_id'],p['zone_version'],p['anchor_labels']);m=p['method']
        if m not in METHODS or proof_keys[k]!=1:reasons[m+'|DUPLICATE_OR_METHOD_UNKNOWN']+=1;continue
        if (p['instrument_id'],p['source_identity'],p['source_period'],p['source_frame_sha256'],p['captured_source_sha256'],p['captured_at'],p['source_label'])!=(s.instrument_id,s.source_id,s.timeframe,s.frame_digest,s.frame_digest,s.captured_at,_stamp(f.index[-1])):
            reasons[m+'|SOURCE_CLOCK_MISMATCH']+=1;continue
        if p.get('formal')is not None or p.get('score')is not None or p.get('Attention')is not None or p.get('historical_actual_known_at')is not None or p['role']not in ('support','resistance'):
            reasons[m+'|ROLE_AUTHORITY_MISMATCH']+=1;continue
        obj=ConditionalRole(**{**p,'anchor_labels':tuple(p['anchor_labels']),'bounds':tuple(p['bounds']),'reaction_ids':tuple(p['reaction_ids']),'projection_model':None if p['projection_model'] is None else tuple(tuple(x)for x in p['projection_model'])})
        if m in ('density','impulse_origin'):
            # Approved research auxiliary, not automatically an effective
            # obstacle. Derived end-clock identities need separate transport.
            if _proof_bound(obj,cache,n-1):aux[m]+=1
            else:reasons[m+'|AUXILIARY_BINDING_UNKNOWN']+=1
            continue
        r=exact.get(k)
        if r is None or r['geometry']is not True or r['anchor']is not True:
            reasons[m+'|EXACT_CURRENT_RAW_IDENTITY_UNPROVED']+=1;continue
        z=r['zone'];lo,hi=map(float,obj.bounds)
        if (lo.hex(),hi.hex())!=(float(z.zone_lower).hex(),float(z.zone_upper).hex())or not 0<lo<=hi:reasons[m+'|GEOMETRY_MISMATCH']+=1;continue
        if m=='horizontal':
            q,_=_role_row(r,audits.get(z),oracle[2],f)
            if q is None or obj.role!=q['role_kind'] or obj.proof_id!=_proof(s,f,z,m,q['role_kind'],f.index[-1],(),None).proof_id:
                reasons[m+'|ROLE_REPLAY_UNPROVED']+=1;continue
            role_proved.add(k);role_by_key[k]=obj.role
            if z.zone_stars<3:reasons[m+'|VALID_ROLE_BUT_BELOW_ORIGINAL_OBSTACLE_STAR_GATE']+=1;continue
            if v2_role_conversion is True and 'role_conversion' in z.evidence_types:
                from .hybrid_native_conversion_obstacles import exact_native_h4_conversion
                witness,reason=exact_native_h4_conversion(f,r,audits.get(z),oracle[2]['horizontal'],k,s,synthetic=synthetic)
                reasons['horizontal|'+reason]+=1
                if witness is not None:
                    known.append(witness);mapped.add(k);continue
                # Missing finer retest proof preserves the legacy horizontal
                # conditional reference but grants no converted-role witness.

        elif m in ('trendline','channel'):
            if not (_proof_bound(obj,cache,n-1) or nested_proved.get(obj.proof_id)==obj) or obj.projection_model is None or obj.role!=z.kind or _project_index(dict(obj.projection_model),n-1).hex()!=lo.hex() or lo!=hi or obj.proof_id!=_proof(s,f,z,m,obj.role,pd.Timestamp(obj.modeled_at),obj.reaction_ids,dict(obj.projection_model)).proof_id:
                reasons[m+'|DYNAMIC_PROJECTION_OR_ROLE_UNPROVED']+=1;continue
        else:
            reasons[m+'|NO_INDEPENDENT_CURRENT_ROLE']+=1;continue
        role_proved.add(k);role_by_key[k]=obj.role;mapped.add(k);known.append(dict(method=m,identity=k,role=obj.role,bounds=[lo,hi],proof_id=obj.proof_id,
            role_scope='CURRENT_CONDITIONAL_VALID_RAW_HORIZONTAL'if m=='horizontal'else'CURRENT_CONDITIONAL_DYNAMIC_PROJECTION',formal=None))
    # Explicit private current path; legacy inventories retain exact receipts.
    # Reuse exact independent oracle and cached raw geometry.
    if v2_neutral_density is True:
        from .hybrid_neutral_density_obstacles import exact_neutral_density
        if stats['density']['detector_oracle_full_multiset_equal'] is True:
            for k,r in exact.items():
                if k[0]!='density':continue
                witness=exact_neutral_density(f,r,oracle[2]['density'],k,s.frame_digest)
                if witness is None:
                    reasons['density|V2_NEUTRAL_RAW_ANCHORS_UNPROVED']+=1;continue
                if k in mapped:raise ValueError('V2_NEUTRAL_DENSITY_ROLE_DUPLICATE')
                known.append(witness);mapped.add(k);role_proved.add(k);role_by_key[k]='both'
    per={}
    for m in METHODS:
        subset=[r for r in raw if r['method']==m];matched=sum(k[0]==m for k in mapped);exact_n=sum(r['geometry']is True and r['anchor']is True for r in subset)
        terminal=sum((a:=audits.get(r['zone']))is not None and a.state=='MATCH' and a.expected_status in ('INVALID','EXPIRED','FAILED_BREAK','CONVERSION_EXPIRED')for r in subset) if m=='horizontal'else 0
        proved_n=sum(k[0]==m for k in role_proved)
        per[m]={'raw_geometry_count':len(subset),'independent_geometry_anchor_count':exact_n,
            'raw_geometry_universe_complete':stats[m]['detector_oracle_full_multiset_equal']is True,
            'known_local_opposing_role_eligible_geometry_count':matched,'research_auxiliary_role_count':aux[m],
            'known_valid_raw_role_count':proved_n,'verified_terminal_raw_count':terminal,'known_valid_role_below_obstacle_gate_count':proved_n-matched,
            'remaining_raw_role_or_identity_unknown_count':max(0,len(subset)-proved_n-terminal),
            'scope':('CURRENT_LOCAL_HORIZONTAL_VALID_ONLY'if m=='horizontal'else'CURRENT_D1_H4_NESTED_SYNTHETIC_ONLY'if m in ('trendline','channel') and nested_d1_context is not None else'CURRENT_H4_CONDITIONAL_DYNAMIC_PROJECTION_ONLY'if m in ('trendline','channel')and s.timeframe=='H4'else'CURRENT_H4_AUXILIARY_NOT_EFFECTIVE_OBSTACLE'if m in ('density','impulse_origin')and s.timeframe=='H4'else'ROLE_OR_FINER_SOURCE_UNPROVED'),
            'formal_fused_membership_verified':False}
        if m=='density' and v2_neutral_density is True:
            per[m]['scope']='CURRENT_CONDITIONAL_NEUTRAL_DENSITY_BOTH_NOT_DIRECTIONAL_A'
    raw_geometry=[]
    for r in raw:
        z=r['zone'];m=r['method'];k=key(m,z.zone_id,z.zone_version,[_stamp(x)for x in z.anchor_dates]);a=audits.get(z)if m=='horizontal'else None
        geometry=r['geometry']is True and r['anchor']is True and raw_keys[k]==1
        status='UNKNOWN_RAW_ROLE';role=None
        if not geometry:status='RAW_GEOMETRY_OR_IDENTITY_UNKNOWN'
        elif k in mapped:status='EXACT_CURRENT_VALID_RAW_ROLE';role=role_by_key[k]
        elif k in role_proved and m=='horizontal':status='EXACT_CURRENT_VALID_ROLE_BELOW_STAR_GATE';role=role_by_key[k]
        elif m=='horizontal' and a is not None and a.state=='MATCH' and a.expected_status in ('INVALID','EXPIRED','FAILED_BREAK','CONVERSION_EXPIRED'):
            status='EXACT_CURRENT_TERMINAL_'+a.expected_status
        elif m in ('density','impulse_origin'):status='RAW_ROLE_UNKNOWN_AUXILIARY_NOT_INDEPENDENT_OBSTACLE'
        elif m in ('trendline','channel'):status='UNKNOWN_CURRENT_DYNAMIC_ROLE_OR_PROJECTION'
        elif m in ('gap','fibonacci'):status='NO_INDEPENDENT_CURRENT_ROLE_PROOF'
        raw_geometry.append(dict(method=m,identity=k,bounds=[float(z.zone_lower),float(z.zone_upper)],geometry=geometry,role_state=status,proved_role=role))

    atr=float(compute_indicators(f).atr20_prev.iloc[-1])
    per['fibonacci']['fibonacci_context']=audit_fibonacci_context(cache,(root,oracle,audits))
    complete=complete_geometry(per,eligible_context=True)
    graph=make_graph(s.timeframe,atr,raw_geometry,complete)
    return {'schema':'GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
        'instrument_id':s.instrument_id,'source':s.source_id,'period':s.timeframe,'snapshot_id':digest([s.instrument_id,s.source_id,s.timeframe,s.captured_at,s.frame_digest]),
        'source_frame_sha256':s.frame_digest,'market_clock_basis':'SOURCE_COMPLETE_LABEL_NOMINAL_NOT_HISTORICAL_ACTUAL_KNOWLEDGE','dynamic_projection_basis':'EXACT_CURRENT_SOURCE_ROOT_IF_PROVED','current_previous_ATR20':atr,'raw_geometry_in_memory':raw_geometry,'conservative_graph_in_memory':graph,'current_market_label':_stamp(f.index[-1]),'per_method':per,'reasons':dict(reasons),'known_geometry':known,
        'actual_global_first_obstacle_verified':False,'effective_target':None,'formal':None,'score_authority':False}

def diagnose(detail,inv):
    if (detail.get('candidate_id')is None or detail.get('snapshot_id')!=inv['snapshot_id']or detail.get('instrument_id')!=inv['instrument_id']or detail.get('execution_period')!=inv['period'] or detail.get('current_market_label')!=inv['current_market_label']):raise ValueError('SEVEN_OBSTACLE_CANDIDATE_BINDING')
    entry=detail.get('reference_current_close');d=detail.get('direction')
    out={'scope':'CURRENT_SEVEN_METHOD_KNOWN_LOCAL_GEOMETRY_ONLY','M5':'LOCKED','candidate_id':detail['candidate_id'],'snapshot_id':detail['snapshot_id'],'per_method':inv['per_method'],
         'known_local_nearest_edge':None,'known_local_distance':None,'known_local_method':None,'local_geometric_space_to_risk':None,'global_first_obstacle':None,'effective_target':None,'reference_RR':None,'net_RR':None,'cost_status':'UNKNOWN','market_clock_basis':inv.get('market_clock_basis','UNKNOWN'),'dynamic_projection_basis':inv.get('dynamic_projection_basis','UNKNOWN'),'score_authority':False,'unknown_nearer_possible':True,'reason':'LOCAL_ROLE_OR_GLOBAL_SCOPE_UNPROVED'}
    if not _pos(entry)or d not in ('long','short'):return out
    # Original 4ATR is the execution-period source scale, not an invented
    # cross-period filter. If absent, retain geometry inventory only.
    atr=inv.get('current_previous_ATR20')
    if not _pos(atr):return out
    desired='resistance'if d=='long'else'support';eligible=[]
    from .hybrid_neutral_density_obstacles import opposing
    for r in inv['known_geometry']:
        if not opposing(r,desired):continue
        lo,hi=r['bounds']
        if hi<entry if d=='long'else lo>entry:continue
        edge=lo if d=='long'else hi;distance=max(0.,edge-entry if d=='long'else entry-edge)
        if distance<=4*atr:eligible.append((distance,edge,r['method'],r))
    if not eligible:return {**out,'reason':'NO_KNOWN_LOCAL_OPPOSING_GEOMETRY_WITHIN_4ATR'}
    closest=min(x[0]for x in eligible);rows=[x for x in eligible if x[0]==closest]
    if closest==0 or len(rows)!=1:return {**out,'reason':'KNOWN_LOCAL_GEOMETRY_OVERLAPPING_OR_TIED'}
    distance,edge,m,selected=rows[0]
    out.update(known_local_nearest_edge=edge,known_local_distance=distance,known_local_method=m,reason='NEAREST_KNOWN_RAW_LOCAL_GEOMETRY_NOT_EFFECTIVE_FIRST_OBSTACLE')
    if selected.get('obstacle_kind')=='role_conversion':out['known_local_obstacle_kind']='role_conversion'
    stop=detail.get('conditional_model_protection')
    # Raw boundary / model risk at observed composite close. This is not a
    # buffered target, RR or a fill claim; other closer unknowns may exist.
    if _pos(stop)and (stop<entry if d=='long'else stop>entry):out['local_geometric_space_to_risk']=distance/abs(entry-stop)
    if 'raw_geometry_in_memory'in inv:
        out['local_corridor']=audit_corridor(period=inv['period'],entry=entry,direction=d,atr=atr,raw=inv['raw_geometry_in_memory'],
            coverage=inv['per_method'],selected=selected,graph=inv['conservative_graph_in_memory'],stop=stop)
    return out


def entry_corridors(detail,inv,reference):
    """Evaluate conservative seven-method fusion envelopes at EACH planned entry.

    The prior close-only corridor is not transferable to an entry. This
    calculation uses the same full owner inventory and stage buffer basis,
    retains unknown possible closer members, and computes a conditional
    current LOCAL buffered-space floor from the necessary geometry envelope.
    Only singleton closure permits an exact LOCAL raw target scenario.
    No current/future fill, higher-scope or actual fusion/target/RR grant.
    """
    from .hybrid_conditional_plan import build
    from .hybrid_known_seven_path_reference import _stage_basis
    from src.production.costs import gross_rr
    plan=build(detail)
    if (plan!=detail.get('conditional_plan') or
        inv.get('schema')!='GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1' or inv.get('M5')!='LOCKED'
        or inv.get('publication')!='BLOCKED_PRIVATE_ONLY' or inv.get('score_authority')is not False
        or inv.get('actual_global_first_obstacle_verified')is not False or
        any(inv.get(k)!=detail.get(v) for k,v in (('snapshot_id','snapshot_id'),('instrument_id','instrument_id'),
                                                  ('period','execution_period'),('current_market_label','current_market_label'))) or
        reference.get('schema')!='GDT_PRIVATE_KNOWN_SEVEN_PATH_REFERENCES_V1' or
        reference.get('reference_sha256')!=digest({k:v for k,v in reference.items()if k!='reference_sha256'}) or
        reference.get('candidate_id')!=detail['candidate_id'] or
        reference.get('snapshot_id')!=inv['snapshot_id'] or reference.get('source_frame_sha256')!=inv['source_frame_sha256'] or
        reference.get('plan_sha256')!=plan['plan_sha256'] or reference.get('score_authority')is not False or
        reference.get('M5')!='LOCKED' or reference.get('publication')!='BLOCKED_PRIVATE_ONLY' or reference.get('unknown_nearer_possible')is not True or
        any(reference.get(k)is not None for k in ('global_first_obstacle','net_RR','actual_fill'))):
        raise ValueError('ENTRY_CORRIDOR_OWNER_REFERENCE_BINDING')
    basis=_stage_basis(detail,plan)
    if basis is None:return []
    q,stop,paths=basis;side=detail['direction'];sign=1 if side=='long'else -1
    refs=reference['paths']
    if len(paths)!=len(refs):raise ValueError('ENTRY_CORRIDOR_PATH_COUNT')
    out=[]
    for path,r in zip(paths,refs,strict=True):
        entry=path['reference_price']
        if (r['path']!=path['path'] or r['reference_entry']!=entry or r['reference_stop']!=stop or r['risk_distance']!=abs(entry-stop)):
            raise ValueError('ENTRY_CORRIDOR_PATH_BINDING')
        edge=r.get('nearest_known_raw_edge')
        result={'path':path['path'],'entry':entry,'risk_distance':abs(entry-stop),
            'scope':'CONDITIONAL_CURRENT_LOCAL_GEOMETRY_AT_PLANNED_ENTRY_ONLY','source_frame_sha256':inv['source_frame_sha256'],
            'reference_sha256':reference['reference_sha256'],'M5':'LOCKED','formal':None,'score_authority':False,
            'global_first_obstacle':None,'effective_target':None,'net_RR':None,'actual_fill':None,
            'local_conditional_buffered_reward_floor':None,'local_conditional_gross_RR_floor':None,
            'singleton_local_reference_target':None,'singleton_local_reference_gross_RR':None,'corridor':None,
            'status':'NO_SELECTED_KNOWN_ROLE_EDGE'}
        if edge is not None:
            selected=[z for z in inv['known_geometry']if z['proof_id']==r.get('nearest_role_proof_id') and
                z['method']==r['nearest_known_raw_method'] and (z['role']==('resistance'if sign==1 else'support') or z['method']=='density' and z['role']=='both')
                and z['bounds'][0 if sign==1 else 1]==edge]
            if len(selected)!=1:raise ValueError('ENTRY_CORRIDOR_SELECTED_ROLE_BINDING')
            atr=inv['current_previous_ATR20']
            # Graph was built at current prior ATR, while stage 4ATR is
            # from original A/B/shape; never change graph width to fit path.
            if _pos(atr) and abs(edge-entry)<=4*atr:
                c=audit_corridor(period=inv['period'],entry=entry,direction=side,atr=atr,
                    raw=inv['raw_geometry_in_memory'],coverage=inv['per_method'],selected=selected[0],
                    graph=inv['conservative_graph_in_memory'],stop=stop)
                result['corridor']=c;result['status']=c['reason']
                lower=c['necessary_possible_distance_lower_bound']
                if lower is not None and c['eligible_context_geometry_complete'] is True:
                    # This is the nonnegative floor of buffered space, not
                    # the RR of an effective target. Even a zero floor is a
                    # real outcome, distinct from missing geometry.
                    floor=max(0.,lower-q['target_buffer'])
                    result['local_conditional_buffered_reward_floor']=floor
                    result['local_conditional_gross_RR_floor']=floor/abs(entry-stop)
                if c['local_corridor_closed'] is True:
                    target=edge-sign*q['target_buffer'];rr=gross_rr(entry,stop,target,side)
                    if rr is not None:
                        if (r['known_subset_buffered_target']!=target or r['gross_scenario_RR']!=rr):
                            raise ValueError('ENTRY_CORRIDOR_SINGLETON_PARITY')
                        result.update(singleton_local_reference_target=target,singleton_local_reference_gross_RR=rr)
            else:result['status']='OUTSIDE_CURRENT_GRAPH_4ATR_SCOPE'
        result['receipt_sha256']=digest(result);out.append(result)
    return out


def corridor_display(detail):
    """Narrow private display of exact path-bound local observations only."""
    ref=detail.get('known_seven_path_reference') or {}; rows=detail.get('entry_local_corridors')
    if not isinstance(rows,list) or not rows:return []
    refs=ref.get('paths',())
    if (len(rows)!=len(refs) or ref.get('reference_sha256')!=digest({k:v for k,v in ref.items()if k!='reference_sha256'})
            or ref.get('candidate_id')!=detail.get('candidate_id') or ref.get('snapshot_id')!=detail.get('snapshot_id')):return []
    out=[]
    for p,q in zip(rows,refs):
        if (p.get('receipt_sha256')!=digest({k:v for k,v in p.items()if k!='receipt_sha256'})
                or p.get('scope')!='CONDITIONAL_CURRENT_LOCAL_GEOMETRY_AT_PLANNED_ENTRY_ONLY'
                or p.get('M5')!='LOCKED' or p.get('score_authority')is not False
                or any(k not in p or p[k] is not None for k in ('formal','global_first_obstacle','effective_target','net_RR','actual_fill'))
                or p.get('source_frame_sha256')!=ref.get('source_frame_sha256')
                or p.get('reference_sha256')!=ref.get('reference_sha256')
                or p.get('path')!=q.get('path') or p.get('entry')!=q.get('reference_entry')
                or p.get('risk_distance')!=q.get('risk_distance')):return []
        out.append({k:p[k] for k in ('path','status','local_conditional_buffered_reward_floor','local_conditional_gross_RR_floor',
                                   'singleton_local_reference_target','singleton_local_reference_gross_RR')})
    return out
