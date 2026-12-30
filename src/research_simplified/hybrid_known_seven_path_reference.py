"""Per-layout nearest independently retained raw-role subset references.

Same current owner only. More inclusive than the existing horizontal subset,
still NOT a global first obstacle, future projection, net RR or score proof.
"""
from math import isfinite
from src.production.g import buffers
from src.production.costs import gross_rr
from .hybrid_conditional_plan import build,_owned,_one,_pos,_risk,_g12_origin_scope
from .hybrid_math import digest,_stamp

def _stage_basis(d,p):
    a=_owned(d);s=d['strategy'];side=d['direction']
    if s=='PA':
        e=_one(a,'protection_valid','CONDITIONAL_PA_PROTECTION')
        if not e or e!=d.get('conditional_reference'):return None
        q=e.get('conditional_target_buffer_basis');stop=p['conditional_model_protection'];paths=p['reference_entry_paths']
    elif s in ('G1','G2'):
        e=_one(a,'g12_approach','G12_APPROACH_GATE')
        ref=(d.get('conditional_reference')or{}).get('prospective_layout')or{}
        if (not e or e.get('prospective_reference')!=ref or e.get('known_local_obstacle')!=p.get('known_local_obstacle')
            or e.get('approach_gate',{}).get('approach')is not True or e.get('approach_gate',{}).get('adverse_close')is not False
            or not _g12_origin_scope(d)
            or ref.get('prospective_tick_basis') not in ('OWNER_VERIFIED_TICK','EXPLICIT_CONDITIONAL_TICK')):return None
        q=ref.get('reference_buffer_basis');stop=p['provisional_watch_boundary'];paths=p.get('provisional_watch_paths',[])
        try:
            bar=e['current_bar']
            if (len(bar)!=1 or _stamp(bar[0][0])!=_stamp(d['current_market_label']) or
                float.fromhex(bar[0][4])!=q['current_close'] or q['current_close']!=d['reference_current_close']):return None
            _,sb,tb=buffers(d['instrument_id'],'D1',q['tick_size'],q['atr_prior'])
            sign=1 if side=='long'else -1
            if q['stop_buffer']!=sb or q['target_buffer']!=tb or stop!=p['observation_zone'][0 if sign==1 else 1]-sign*sb:return None
        except (TypeError,ValueError,KeyError,IndexError,AttributeError):return None
    elif s in ('G3','G4','G5','G6'):
        e=_one(a,'protection_valid','CONDITIONAL_G_BREAKOUT_PROTECTION')
        if not e:return None
        q=e.get('layout_basis');stop=p['conditional_model_protection'];paths=p['reference_entry_paths']
    else:return None
    if not isinstance(q,dict) or not all(_pos(q.get(k)) for k in ('tick_size','atr_prior','target_buffer')) or not _pos(stop) or not paths:
        return None
    if q['target_buffer']!=max(q['tick_size'],.05*q['atr_prior']):return None
    if len({v['path'] for v in paths})!=len(paths):return None
    for v in paths:
        r=_risk([v['reference_price']],stop,side)
        if r is None or r[0]!=v.get('provisional_distance'if s in ('G1','G2')else'conditional_risk_distance') or v.get('actual_fill') is not None:return None
    return q,stop,paths

def exclusive_pa_ranges(plan,rows,direction,*,verified_status):
    """Two mutually exclusive PA reference paths, not two positions.

    Reuse the exact already evaluated path targets; an unresolved branch,
    overlap, or nonpositive reward leaves the pair range unknown.
    """
    pairs=plan.get('conditional_pa_oco_observations',[])
    if not pairs:return []
    by={r['path']:r for r in rows}
    if len(by)!=len(rows):raise ValueError('PA_OCO_DUPLICATE_REFERENCE_PATH')
    result=[]
    for q in pairs:
        names=q['constituent_paths']
        if names not in (['E2','E5'],['E2','E6'],['E2','E7']) or q['path']!='E8_'+names[1]:
            raise ValueError('PA_OCO_REFERENCE_PAIR')
        if any(n not in by for n in names):raise ValueError('PA_OCO_REFERENCE_MISSING_PATH')
        parts=[by[n] for n in names]
        if ([r['reference_entry']for r in parts]!=q['conditional_entry_references']
            or any(r['reference_stop']!=q['conditional_model_protection']for r in parts)
            or sorted(r['risk_distance']for r in parts)!=q['exclusive_reference_risk_range']):
            raise ValueError('PA_OCO_REFERENCE_ENTRY_BINDING')
        values=[]
        for r in parts:
            if r['status']!=verified_status:continue
            v=gross_rr(r['reference_entry'],r['reference_stop'],r['known_subset_buffered_target'],direction)
            if v is None or v!=r['gross_scenario_RR']:raise ValueError('PA_OCO_REFERENCE_GROSS_PARITY')
            values.append(v)
        result.append({'path':q['path'],'constituent_paths':names,
            'known_subset_gross_RR_range':sorted(values)if len(values)==2 else None,
            'known_subset_branch_count':len(values),'first_trigger':None,'actual_fill':None,
            'actual_order':False,'net_RR':None,'global_first_obstacle':None,'score_authority':False})
    return result


def _e1_close_obstacle_conflicts(known,anchor,direction,atr,distance,*,recovery=False):
    """An exact earlier close-based edge/overlap must not silently vanish.

    At the same B close the previous horizontal subset is independently
    retained in the candidate plan. A strictly closer audited edge can
    supersede a farther unresolved edge or tie, never an overlap. After
    a local omission, a higher edge merely at the missing distance does
    not independently identify the omitted local structure.
    """
    from .hybrid_conditional_plan import checked_local_obstacle
    known=checked_local_obstacle(known,direction=direction,entry=anchor)
    if not known:return False
    status=known['status'];prior=known['distance']
    if status=='OVERLAPPING_KNOWN_LOCAL_OBSTACLE':return True
    if status not in ('NEAREST_KNOWN_LOCAL_VALID_RAW_OBSTACLE_ONLY','TIED_KNOWN_LOCAL_OBSTACLES') or not 0<prior<=4*atr:return False
    if distance is None:return True
    return distance>=prior if recovery or status=='TIED_KNOWN_LOCAL_OBSTACLES' else distance>prior


def _e1_signal_close_reference(detail,atoms,eligible,q,stop,*,known_close=None):
    """Original E1 freezes target scope at observed B close, not later fill.

    Current still-valid raw role subset only. The actual first quote and its
    effective global target/stop, reward and execution remain UNKNOWN.
    """
    shape=_one(atoms,'pa_standard_shape','PA_STANDARD_PATTERN')
    if not isinstance(shape,dict) or detail.get('strategy')!='PA':return None
    try:
        bars=shape['bars'];side=detail['direction'];sign=1 if side=='long'else -1
        if (len(bars) not in (1,2) or side not in ('long','short')
            or _stamp(bars[-1][0])!=_stamp(detail['B_nominal_observation'])
            or _stamp(detail['B_nominal_observation'])!=_stamp(detail['current_market_label'])):return None
        anchor=float.fromhex(bars[-1][4])
        if not _pos(anchor) or anchor!=detail.get('reference_current_close'):return None
        risk=sign*(anchor-stop)
        if not _pos(risk):return None
    except (ValueError,TypeError,KeyError,IndexError,AttributeError):return None
    out={'path':'E1','scope':'SIGNAL_CLOSE_FROZEN_KNOWN_RAW_ROLE_SUBSET_NOT_ENTRY_QUOTE',
        'signal_close_anchor':anchor,'conditional_standard_stop':stop,'signal_close_to_stop_distance':risk,
        'status':'NO_KNOWN_ROLE_EDGE_WITHIN_SIGNAL_4ATR','nearest_known_raw_method':None,
        'nearest_known_raw_edge':None,'known_subset_buffered_target':None,
        'actual_first_quote':None,'actual_entry':None,'actual_fill':None,'actual_order':False,
        'global_first_obstacle':None,'effective_target':None,'gross_scenario_RR':None,'net_RR':None,
        'score_authority':False,'unknown_nearer_possible':True}
    choices=[]
    for _,r in eligible:
        lo,hi=r['bounds'];edge=lo if sign==1 else hi
        if hi<anchor if sign==1 else lo>anchor:continue
        distance=max(0.,sign*(edge-anchor))
        if distance<=4*q['atr_prior']:choices.append((distance,edge,r))
    distance=min((z[0]for z in choices),default=None)
    if _e1_close_obstacle_conflicts(known_close,anchor,side,q['atr_prior'],distance):
        out['status']='CLOSE_BOUND_EDGE_DISCREPANCY_NO_TARGET';return out
    if not choices:return out
    near=[z for z in choices if z[0]==distance]
    if distance==0 or len(near)!=1:
        out['status']='KNOWN_ROLE_OVERLAP_OR_TIE_NO_TARGET';return out
    _,edge,r=near[0];target=edge-sign*q['target_buffer']
    out.update(status='NEAREST_EDGE_NO_POSITIVE_BUFFERED_SPACE_FROM_SIGNAL_CLOSE',
               nearest_known_raw_method=r['method'],nearest_known_raw_edge=edge,nearest_role_proof_id=r['proof_id'])
    if r.get('obstacle_kind')=='role_conversion':out['nearest_known_obstacle_kind']='role_conversion'
    if r['method'] in ('trendline','channel'):
        out['future_projection_must_be_rechecked']=True
    if _pos(target) and sign*(target-anchor)>0:
        out.update(status='CONDITIONAL_SIGNAL_CLOSE_KNOWN_ROLE_SUBSET_TARGET_ONLY',known_subset_buffered_target=target)
    return out


def _overlap_reconciliation(plan,eligible,current_close,side):
    """Exact re-identification of *every* original overlapping horizontal.
    Cannot clear older summaries without witnesses or mismatched identities.
    No assumption of future validity, formal obstacle or complete geometry.
    """
    from .hybrid_conditional_plan import checked_local_obstacle
    q=checked_local_obstacle(plan.get('known_local_obstacle'),direction=side,entry=current_close)
    if not q or not q.get('overlap_members'):return None
    rows=[]
    for m in q['overlap_members']:
        matches=[]
        for _,r in eligible:
            ident=r['identity'];zid=ident[1] if isinstance(ident,(list,tuple)) and len(ident)==4 and ident[0]=='horizontal' else ident
            if r['method']=='horizontal' and zid==m['zone_id']:
                matches.append(r)
        if len(matches)!=1 or matches[0]['bounds']!=m['bounds']:return None
        rows.append({**m,'proof_id':matches[0]['proof_id']})
    return {'scope':'EXACT_CURRENT_OVERLAP_MEMBER_REIDENTIFICATION_ONLY',
            'observed_close':current_close,'members':rows,'score_authority':False}


def _checked_overlap_reconciliation(plan,ref,current_close,side):
    """Structural check in report comparison; source replay still mandatory."""
    from .hybrid_conditional_plan import checked_local_obstacle
    q=checked_local_obstacle(plan.get('known_local_obstacle'),direction=side,entry=current_close)
    r=ref.get('close_overlap_reconciliation')
    if not isinstance(r,dict) or not q or not q.get('overlap_members'):return False
    if (r.get('scope')!='EXACT_CURRENT_OVERLAP_MEMBER_REIDENTIFICATION_ONLY'
        or r.get('observed_close')!=current_close or r.get('score_authority')is not False):return False
    rows=r.get('members')
    return (isinstance(rows,list) and all(isinstance(m,dict) and set(m)=={'zone_id','bounds','proof_id'}
             and isinstance(m['proof_id'],str) and len(m['proof_id'])==64 for m in rows)
            and [{k:m[k]for k in ('zone_id','bounds')}for m in rows]==q['overlap_members'])


def _missing_nearer_close_edge(plan,entry,sign,atr,distance,*,current_close=None,recovery=False,overlap_reconciled=False):
    """A retained observed-close barrier cannot disappear at prospective entry.

    Exact touching is an overlap, not free space. A retained tied coordinate
    also cannot be replaced by one unidentified edge at that coordinate.
    When only the tie distance is retained, bound its original rounded
    subtraction conservatively, without manufacturing raw role identity.
    A higher edge may restore a conditional reference only if strictly nearer.
    """
    from decimal import Decimal
    from math import nextafter
    q=plan.get('known_local_obstacle')
    if not isinstance(q,dict):return False
    status=q.get('status')
    if status=='NEAREST_KNOWN_LOCAL_VALID_RAW_OBSTACLE_ONLY':
        edge=q.get('nearest_known_edge')
        if not _pos(edge):return False
        d=sign*(edge-entry)
        if not 0<=d<=4*atr:return False
        # A true retained zero-distance overlap already blocks in the local
        # subset itself. Otherwise demand no farther invented scenario.
        return distance is None or (distance>=d if recovery else distance>d)
    if status=='OVERLAPPING_KNOWN_LOCAL_OBSTACLE':
        # The observed-close diagnostic deliberately retained neither the
        # overlap member identities nor their bounds. A distinct planned
        # entry cannot prove that it escaped that interval, and a closer
        # higher-period edge cannot remove its possible overlap. Keep the
        # original ambiguity unless the per-entry subset itself overlaps
        # (which already emits no scenario).
        return not overlap_reconciled and (distance is None or recovery or distance>0)
    if status!='TIED_KNOWN_LOCAL_OBSTACLES' or not _pos(current_close) or not _pos(q.get('distance')):return False
    if not _pos(entry):return False
    delta=Decimal(sign)*(Decimal(float(current_close))-Decimal(float(entry)))
    tied=float(q['distance'])
    # Each exact unrounded edge distance is within its adjacent float
    # interval, overapproximated deliberately (no invented exact edge).
    lo=delta+Decimal(nextafter(tied,0.))
    hi=delta+Decimal(nextafter(tied,float('inf')))
    if hi<0 or lo>Decimal(float(4*atr)):return False
    lo=max(lo,Decimal(0))
    if distance is None:return True
    # If locally observed overlap is exact it is already non-executable.
    return (recovery or distance!=0) and Decimal(float(distance))>=lo


def calculate(detail,inv):
    out={'schema':'GDT_PRIVATE_KNOWN_SEVEN_PATH_REFERENCES_V1','publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED',
         'candidate_id':detail['candidate_id'],'snapshot_id':detail['snapshot_id'],'actual_fill':None,'net_RR':None,
         'score_authority':False,'formal_trade_eligible':None,'global_first_obstacle':None,'unknown_nearer_possible':True,'paths':[]}
    if (inv.get('schema')!='GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1' or inv.get('M5')!='LOCKED'
        or inv.get('publication')!='BLOCKED_PRIVATE_ONLY' or inv.get('score_authority') is not False
        or inv.get('actual_global_first_obstacle_verified') is not False or inv.get('snapshot_id')!=detail.get('snapshot_id')
        or inv.get('instrument_id')!=detail.get('instrument_id') or inv.get('period')!=detail.get('execution_period')
        or inv.get('current_market_label')!=detail.get('current_market_label')):raise ValueError('KNOWN_SEVEN_PATH_OWNER_BINDING')
    from .hybrid_neutral_density_obstacles import role_scope,opposing
    from .hybrid_native_conversion_obstacles import valid_conversion_transport
    p=build(detail)
    if p!=detail.get('conditional_plan'):raise ValueError('KNOWN_SEVEN_PATH_PLAN_BINDING')
    basis=_stage_basis(detail,p)
    if basis is not None:
        atoms=_owned(detail)
        source_frames={v['observation_material'].get('source_frame_sha256') for claim in atoms.values() for v in claim}
        if source_frames!={inv.get('source_frame_sha256')} or None in source_frames:raise ValueError('KNOWN_SEVEN_PATH_CAPTURE_FRAME_BINDING')
        q,stop,paths=basis;side=detail['direction'];sign=1 if side=='long'else -1
        desired='resistance'if side=='long'else'support'
        raw=inv.get('raw_geometry_in_memory')or[];by={digest(r['identity']):r for r in raw}
        if len(by)!=len(raw):raise ValueError('KNOWN_SEVEN_PATH_RAW_ID_COLLISION')
        eligible=[];seen=set()
        for r in inv.get('known_geometry',[]):
            k=digest(r['identity']);v=by.get(k);bounds=r['bounds']
            if (k in seen or v is None or v.get('geometry')is not True or v.get('role_state')!='EXACT_CURRENT_VALID_RAW_ROLE'
                or v.get('proved_role')!=r.get('role') or v.get('method')!=r.get('method') or tuple(v['bounds'])!=tuple(bounds)
                or role_scope(r.get('method'),r.get('role')) is None or r.get('formal') is not None
                or not isinstance(r.get('proof_id'),str) or len(r['proof_id'])!=64
                or not ((r.get('role_scope')==role_scope(r['method'],r['role']) and 'conversion_evidence'not in r and 'obstacle_kind'not in r) or valid_conversion_transport(r,inv))
                or len(bounds)!=2 or not all(_pos(x)for x in bounds)or bounds[0]>bounds[1]):raise ValueError('KNOWN_SEVEN_PATH_ROLE_BINDING')
            seen.add(k)
            if opposing(r,desired):eligible.append((k,r))
        overlap=_overlap_reconciliation(p,eligible,detail.get('reference_current_close'),side)
        if overlap is not None:out['close_overlap_reconciliation']=overlap
        e1=_e1_signal_close_reference(detail,atoms,eligible,q,stop,known_close=p.get('known_local_obstacle'))
        if e1 is not None:out['e1_signal_close_reference']=e1
        for path in paths:
            entry=path['reference_price'];rsk=abs(entry-stop);edges=[]
            for k,r in eligible:
                lo,hi=r['bounds'];edge=lo if side=='long'else hi
                if (hi<entry if side=='long'else lo>entry):continue
                dist=max(0.,sign*(edge-entry))
                if dist<=4*q['atr_prior']:edges.append((dist,edge,k,r))
            distance=min((z[0]for z in edges),default=None)
            nearest=[z for z in edges if z[0]==distance]
            result={'path':path['path'],'reference_entry':entry,'reference_stop':stop,'risk_distance':rsk,
                    'stop_basis':'PROVISIONAL_EARLY_G12'if detail['strategy']in ('G1','G2')else'CONDITIONAL_MODEL_STOP',
                    'status':'NO_KNOWN_ROLE_EDGE_WITHIN_4ATR','nearest_known_raw_method':None,'nearest_known_raw_edge':None,
                    'known_subset_buffered_target':None,'gross_scenario_RR':None}
            if _missing_nearer_close_edge(p,entry,sign,q['atr_prior'],distance,current_close=detail.get('reference_current_close'),overlap_reconciled=overlap is not None):
                result['status']='CLOSE_BOUND_NEARER_EDGE_MISSING_NO_SCENARIO'
            elif nearest:
                if distance==0 or len(nearest)!=1:result['status']='KNOWN_ROLE_OVERLAP_OR_TIE_NO_SCENARIO'
                else:
                    _,edge,k,r=nearest[0];target=edge-sign*q['target_buffer'];rr=gross_rr(entry,stop,target,side)
                    result.update(status='CONDITIONAL_KNOWN_ROLE_SUBSET_IF_RETAINED'if rr is not None else'NEAREST_EDGE_NO_POSITIVE_BUFFERED_REWARD',
                        nearest_known_raw_method=r['method'],nearest_known_raw_edge=edge,nearest_role_proof_id=r['proof_id'])
                    if r.get('obstacle_kind')=='role_conversion':result['nearest_known_obstacle_kind']='role_conversion'
                    if rr is not None:result.update(known_subset_buffered_target=target,gross_scenario_RR=rr)
            out['paths'].append(result)
    if detail.get('strategy')=='PA' and out['paths']:
        pairs=exclusive_pa_ranges(p,out['paths'],detail['direction'],verified_status='CONDITIONAL_KNOWN_ROLE_SUBSET_IF_RETAINED')
        if pairs:out['exclusive_pa_ranges']=pairs
    out['source_frame_sha256']=inv.get('source_frame_sha256')
    out['plan_sha256']=p['plan_sha256'];out['reference_sha256']=digest(out)
    return out

def compact_reference_inventory(inv):
    """Retain only the already independently mapped rows for report replay.

    No unproved raw geometry is exported by this receipt; scope remains local.
    """
    known=inv['known_geometry']
    ids={digest(r['identity']) for r in known}
    keys=('schema','M5','publication','score_authority','actual_global_first_obstacle_verified',
          'snapshot_id','instrument_id','period','current_market_label','source_frame_sha256')
    compact={k:inv[k] for k in keys}
    compact.update(known_geometry=known,
        raw_geometry_in_memory=[r for r in inv['raw_geometry_in_memory'] if digest(r['identity']) in ids])
    return {'scope':'EXACT_CURRENT_KNOWN_ROLE_SUBSET_ONLY','raw_geometry_universe_complete':False,
        'inventory':compact,'inventory_sha256':digest(compact)}


def verify_owner_reference(detail,receipt,frame_sha):
    """Re-evaluate exact per-entry obstacle arithmetic from same-owner subset."""
    if (not isinstance(receipt,dict) or set(receipt)!={'scope','raw_geometry_universe_complete','inventory','inventory_sha256'}
        or receipt['scope']!='EXACT_CURRENT_KNOWN_ROLE_SUBSET_ONLY' or receipt['raw_geometry_universe_complete'] is not False
        or receipt['inventory_sha256']!=digest(receipt['inventory'])
        or receipt['inventory'].get('source_frame_sha256')!=frame_sha):
        raise ValueError('KNOWN_SEVEN_PATH_REPORT_INVENTORY')
    if calculate(detail,receipt['inventory'])!=detail.get('known_seven_path_reference'):
        raise ValueError('KNOWN_SEVEN_PATH_REPORT_REPLAY')
    return True


def g_stage_entry_edge_comparison(detail):
    """Compare observed-close and per-entry conditional obstacle geometry.

    The observed close may be beyond a role that lies ahead of the future
    C/D entry (or the provisional G1/G2 watch entry). Never promote a farther close-based edge when the independently
    replayed same-owner entry subset finds a nearer edge (or overlap/tie).
    This is report-only arithmetic; original plan and score remain immutable.
    """
    if detail.get('strategy') not in ('PA','G1','G2','G3','G4','G5','G6'):return []
    early_g12=detail['strategy'] in ('G1','G2')
    ref=detail.get('known_seven_path_reference')
    try:
        plan=build(detail)
        if (plan!=detail.get('conditional_plan') or not isinstance(ref,dict)
            or ref.get('schema')!='GDT_PRIVATE_KNOWN_SEVEN_PATH_REFERENCES_V1'
            or ref.get('reference_sha256')!=digest({k:v for k,v in ref.items()if k!='reference_sha256'})
            or ref.get('candidate_id')!=detail['candidate_id'] or ref.get('snapshot_id')!=detail['snapshot_id']
            or ref.get('plan_sha256')!=plan['plan_sha256'] or ref.get('M5')!='LOCKED'
            or ref.get('publication')!='BLOCKED_PRIVATE_ONLY' or ref.get('score_authority') is not False
            or ref.get('unknown_nearer_possible') is not True or any(ref.get(k) is not None for k in
                ('global_first_obstacle','net_RR','actual_fill','formal_trade_eligible'))):return []
        atoms=_owned(detail)
        if {x['observation_material']['source_frame_sha256']for ts in atoms.values()for x in ts}!={ref['source_frame_sha256']}:return []
        basis=_stage_basis(detail,plan)
        if basis is None:return []
        q,stop,paths=basis
        local={x['path']:x for x in ref['paths']};close_rows=plan.get('early_reference_target_scenarios' if early_g12 else 'conditional_local_target_scenarios',[])
        close={x['path']:x for x in close_rows}
        if len(close)!=len(close_rows):return []
        if len(local)!=len(paths) or len(local)!=len(ref['paths']) or not set(close)<=set(local):return []
        side=detail['direction'];sign=1 if side=='long'else -1
        overlap_ok=_checked_overlap_reconciliation(plan,ref,detail.get('reference_current_close'),side)
        if 'close_overlap_reconciliation' in ref and not overlap_ok:return []
        out=[]
        for p in paths:
            name=p['path'];r=local[name];old=close.get(name);entry=p['reference_price']
            if (r['reference_entry']!=entry or r['reference_stop']!=stop
                or r['risk_distance']!=p['provisional_distance' if early_g12 else 'conditional_risk_distance']
                or r.get('stop_basis')!=('PROVISIONAL_EARLY_G12' if early_g12 else 'CONDITIONAL_MODEL_STOP')):return []
            near=r.get('nearest_known_raw_edge');target=r.get('known_subset_buffered_target');rr=r.get('gross_scenario_RR')
            status=r['status'];observed=None if old is None else plan['known_local_obstacle']['nearest_known_edge']
            old_rr=None if old is None else old['gross_reference_RR' if early_g12 else 'gross_scenario_RR']
            if old is not None and (old['reference_entry']!=entry or old['provisional_reference_stop' if early_g12 else 'conditional_protection']!=stop
                or old['known_subset_buffered_target']!=observed-sign*q['target_buffer']
                or old_rr!=gross_rr(entry,stop,old['known_subset_buffered_target'],side)):return []
            if status in ('CONDITIONAL_KNOWN_ROLE_SUBSET_IF_RETAINED','NEAREST_EDGE_NO_POSITIVE_BUFFERED_REWARD'):
                if (not _pos(near) or not 0<sign*(near-entry)<=4*q['atr_prior']
                    or _missing_nearer_close_edge(plan,entry,sign,q['atr_prior'],sign*(near-entry),current_close=detail.get('reference_current_close'),overlap_reconciled=overlap_ok)):return []
                computed=gross_rr(entry,stop,near-sign*q['target_buffer'],side)
                if status=='CONDITIONAL_KNOWN_ROLE_SUBSET_IF_RETAINED':
                    if target!=near-sign*q['target_buffer'] or rr!=computed or rr is None:return []
                elif computed is not None or target is not None or rr is not None:return []
                rel=('NO_CLOSE_EDGE_SCENARIO' if old is None else
                     'CLOSER_ENTRY_ROLE_SUPERSEDES_CLOSE_EDGE' if sign*(near-observed)<0 else
                     'SAME_KNOWN_EDGE' if near==observed else 'CLOSE_EDGE_NOT_RETAINED_IN_ENTRY_SUBSET')
            elif status in ('KNOWN_ROLE_OVERLAP_OR_TIE_NO_SCENARIO','NO_KNOWN_ROLE_EDGE_WITHIN_4ATR','CLOSE_BOUND_NEARER_EDGE_MISSING_NO_SCENARIO'):
                if near is not None or target is not None or rr is not None:return []
                missing=_missing_nearer_close_edge(plan,entry,sign,q['atr_prior'],None,current_close=detail.get('reference_current_close'),overlap_reconciled=overlap_ok)
                if status=='CLOSE_BOUND_NEARER_EDGE_MISSING_NO_SCENARIO' and not missing:return []
                if status=='NO_KNOWN_ROLE_EDGE_WITHIN_4ATR' and missing:return []
                rel=('ENTRY_OVERLAP_OR_TIE_NO_SCENARIO' if status.startswith('KNOWN_ROLE_OVERLAP') else
                     'CLOSE_BOUND_NEARER_EDGE_MISSING_NO_SCENARIO' if status.startswith('CLOSE_BOUND_') else 'ENTRY_ROLE_EDGE_UNKNOWN')
            else:return []
            out.append({'path':name,'status':rel,'reference_entry':entry,'reference_stop':stop,
                'observed_close_conditioned_edge':observed,'observed_close_conditioned_gross_RR':old_rr,
                'entry_known_subset_edge':near,'entry_known_subset_buffered_target':target,'entry_known_subset_gross_RR':rr,
                'entry_subset_status':status,'dynamic_recheck_required':bool(p.get('future_projection_must_be_rechecked') or r.get('nearest_known_raw_method') in ('trendline','channel')),
                'unknown_nearer_possible':True,'global_first_obstacle':None,'effective_target':None,'reference_RR':None,'net_RR':None,
                'stop_basis':'PROVISIONAL_EARLY_G12' if early_g12 else 'CONDITIONAL_MODEL_STOP',
                'actual_fill':None,'formal_trade_eligible':None,'score_authority':False})
        return out
    except (KeyError,ValueError,TypeError,AttributeError,IndexError,ArithmeticError):return []
