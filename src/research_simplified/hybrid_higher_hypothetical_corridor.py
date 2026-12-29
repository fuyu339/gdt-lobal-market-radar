"""Conservative higher-cycle candidate envelope over actual and oracle-only geometry.
Absent Fibonacci levels are hypotheses (UNKNOWN role, not positions), never qualification.
"""
from collections import Counter
from math import isfinite
from src.production.structure.calculation import METHODS
from src.production.structure.decision_impact import build_decision_influence_graph
from src.indicators import compute_indicators
from .hybrid_math import digest,_stamp
from .hybrid_current_kernel import _frame_digest

def _valid(a,b):
    return all(type(v) in (int,float) and isfinite(v) and v>0 for v in (a,b)) and a<=b

def _signature(kind,lo,hi,anchors):
    return (kind,float(lo).hex(),float(hi).hex(),tuple(anchors))

def build_hypotheses(frame,period,root,oracle):
    raw,stats,_=root;exact=oracle[2]
    if (period not in ('D1','W1','MN') or set(stats)!=set(METHODS) or set(exact)!=set(METHODS)
        or any(stats[m]['detector_oracle_full_multiset_equal'] is not True for m in METHODS if m!='fibonacci')):
        return None
    if Counter(q['method']for q in raw)!=Counter({m:stats[m]['detected']for m in METHODS if stats[m]['detected']}):return None
    receipts={};observed=Counter();missing_keys=set()
    for q in raw:
        m=q['method'];z=q['zone'];lo,hi=float(z.zone_lower),float(z.zone_upper)
        if q['geometry']is not True or q['anchor']is not True or not _valid(lo,hi):return None
        identity=(m,str(z.zone_id),str(z.zone_version),tuple(_stamp(t)for t in z.anchor_dates))
        key=(period,digest(identity))
        if key in receipts:return None
        receipts[key]=dict(timeframe=period,zone_id=key[1],method=m,geometry=(lo,hi),disposition='UNKNOWN',current_role=None)
        if m=='fibonacci':
            anchors=tuple(int(frame.index.get_loc(t))for t in z.anchor_dates)
            observed[_signature(z.kind,lo,hi,anchors)]+=1
    potential=Counter()
    for kind,a,b,anchors in exact['fibonacci']:
        lo,hi=float(a),float(b)
        if kind!='unknown'or not _valid(lo,hi)or len(anchors)!=2 or not 0<=anchors[0]<anchors[1]<len(frame):return None
        potential[_signature(kind,lo,hi,anchors)]+=1
    if any(v!=1 for v in observed.values())or any(v!=1 for v in potential.values())or observed-potential:return None
    for k in potential-observed:
        kind,l,h,anchors=k;lo,hi=float.fromhex(l),float.fromhex(h)
        key=(period,digest(['ORACLE_ONLY_UNKNOWN_FIB_HYPOTHESIS',period,k]))
        if key in receipts:return None
        receipts[key]=dict(timeframe=period,zone_id=key[1],method='fibonacci',geometry=(lo,hi),disposition='UNKNOWN',current_role=None)
        missing_keys.add(key)
    atr=float(compute_indicators(frame).atr20_prev.iloc[-1])
    if not isfinite(atr)or atr<=0:return None
    graph=build_decision_influence_graph(receipts,{}, {period:atr})
    if graph['base_preserved']is not True or len(graph['component_by_member_role'])!=2*len(receipts):return None
    return {'period':period,'graph':graph,'missing_keys':missing_keys,'receipts_in_memory':receipts,'actual_raw_count':len(raw),
            'hypothesis_count':len(receipts),'higher_frame_sha256':_frame_digest(frame)[1],
            'actual_geometry_complete':stats['fibonacci']['detector_oracle_full_multiset_equal']is True and not missing_keys,
            'formal_exclusions_added':0}

def audit(entry,side,selected_edge,subset):
    """Necessary geometry only for a known higher-cycle edge; no target grant."""
    if side not in ('long','short')or not _valid(entry,entry)or not _valid(selected_edge,selected_edge):return None
    sign=1 if side=='long'else -1;limit=sign*(selected_edge-entry)
    if limit<=0:return None
    wanted='resistance'if side=='long'else'support';near=[]
    for node in subset['graph']['nodes'].values():
        if node['role']!=wanted or node['timeframe']!=subset['period']:continue
        lo,hi=node['bounds']
        if hi<entry if sign==1 else lo>entry:continue
        distance=max(0.,sign*((lo if sign==1 else hi)-entry))
        if distance<=limit:near.append((distance,node))
    members={k for _,node in near for k in node['members']}
    if not near:return None
    out={'schema':'GDT_HIGHER_CYCLE_CANDIDATE_D02_HYPOTHESIS_V1','period':subset['period'],'M5':'LOCKED',
         'scope':'CONDITIONAL_NECESSARY_GEOMETRY_NOT_FORMAL','actual_raw_count':subset['actual_raw_count'],
         'higher_frame_sha256':subset['higher_frame_sha256'],'graph_sha256':subset['graph']['decision_graph_sha256'],
         'all_oracle_hypothesis_count':subset['hypothesis_count'],'absent_fib_unknown_hypotheses':len(subset['missing_keys']),
         'actual_geometry_complete':subset['actual_geometry_complete'],'unresolved_possible_components':len(near),
         'unresolved_possible_raw_members':len(members),'absent_fib_in_relevant_components':len(members&subset['missing_keys']),
         'possible_component_distance_lower_bound':min(x[0]for x in near),
         'selected_known_edge_distance':limit,'formal_exclusions_added':0,'global_first_obstacle':None,'effective_target':None,
         'net_RR':None,'score_authority':False,'actual_fusion_replayed':False}
    out['receipt_sha256']=digest(out)
    return out

def refine_horizontal(frame,period,root,oracle,audits,subset,*,members):
    """Conditional horizontal direction and cutoff membership only. Original superset unchanged."""
    from dataclasses import asdict
    from .hybrid_math import _role_row
    if subset.get('higher_frame_sha256')!=_frame_digest(frame)[1] or subset.get('period')!=period:
        return None
    raw=root[0];receipts={k:dict(v)for k,v in subset['receipts_in_memory'].items()}
    ind=compute_indicators(frame)
    if not isinstance(members,tuple):return None  # exact same snapshot output; no second detector pass
    member_counts=Counter(str(z.zone_id)for z in members)
    member_by={str(z.zone_id):z for z in members}
    terminals={'FAILED_BREAK','CONVERSION_EXPIRED','TESTING','CONVERSION_PENDING'}
    proven={};excluded={}
    for q in raw:
        if q['method']!='horizontal':continue
        z=q['zone'];a=audits.get(z);zid=str(z.zone_id)
        if a is None or a.state!='MATCH' or q['geometry']is not True or q['anchor']is not True:continue
        anchors=tuple(int(frame.index.get_loc(t))for t in z.anchor_dates)
        exact=[r for r in oracle[2]['horizontal']if r[0]==a.original_kind and tuple(r[3])==anchors]
        if len(exact)!=1 or tuple(float(x).hex()for x in exact[0][1:3])!=tuple(float(x).hex()for x in (z.zone_lower,z.zone_upper)):continue
        identity=('horizontal',zid,str(z.zone_version),tuple(_stamp(t)for t in z.anchor_dates))
        key=(period,digest(identity));r=receipts.get(key)
        if r is None:raise ValueError('HYPOTHESIS_HORIZONTAL_ID')
        witness={'raw_digest':digest(asdict(z)),'audit_digest':digest(asdict(a)),
                'exact_geometry':r['geometry'],'frame_sha256':subset['higher_frame_sha256'],
                'status':a.expected_status,'actual_usable_count':member_counts[zid]}
        if a.expected_status in terminals and z.active is False and member_counts[zid]==0:
            excluded[key]=witness
            r['disposition']='EXCLUDED_THIS_CUTOFF'
        elif z.active is True and a.expected_status=='VALID' and member_counts[zid]==1 and member_by[zid]==z:
            role,_=_role_row(q,a,oracle[2],frame)
            if role is None:continue
            proven[key]=witness
            r.update(disposition='VERIFIED_HORIZONTAL',current_role=role['role_kind'])
    atr=float(ind.atr20_prev.iloc[-1])
    graph=build_decision_influence_graph(receipts,{}, {period:atr})
    if graph['base_preserved']is not True or set(graph['exclusions'])!=set(excluded):return None
    if not set(graph['component_by_member_role'])<=set(subset['graph']['component_by_member_role']):return None
    return {**subset,'graph':graph,'refined_receipts_in_memory':receipts,'role_binding_scope':'CONDITIONAL_SAME_PREFIX_ROLE_AND_ACTUAL_USABLE_ONLY',
            'horizontal_cutoff_excluded':len(excluded),'horizontal_role_proved':len(proven),
            'conditional_cutoff_exclusion_sha256':digest(sorted(excluded.items())),
            'conditional_role_binding_sha256':digest(sorted(proven.items())),
            'conditional_graph_role_slots':len(graph['component_by_member_role']),
            'original_graph_role_slots':len(subset['graph']['component_by_member_role']),
            'formal_exclusions_added':0}

def synthetic_weekly_dynamic_proofs(frame,root,*,daily,synthetic,instrument,source,captured_at):
    """Exact synthetic completed-week roles and their original projection model."""
    if (synthetic is not True or not isinstance(instrument,str) or not instrument.startswith('SYNTHETIC_') or source!='SYNTHETIC_FIXTURE'
        ):return None
    import pandas as pd
    from dataclasses import asdict,replace
    from .hybrid_higher_context import _aggregate
    from .hybrid_math import _snapshot_exact
    from .hybrid_nonhorizontal_roles import _dynamic_model
    from src.production.structure.role_audit import audit_dynamic_role
    from src.production.structure.reviewer import _verify_reaction,_tr_atr
    from src.production.structure import Reaction
    expected=pd.date_range(frame.index[0],frame.index[-1],freq='W-SUN',tz='UTC')
    if not frame.index.equals(expected):return None
    groups=[((t-pd.Timedelta(days=6)).date(),t.date(),0,0,True)for t in frame.index]
    # Exact independently repeated aggregation and actual complete synthetic bar-end clock.
    rebuilt=_aggregate(daily,groups)
    if _frame_digest(rebuilt)!=_frame_digest(frame):return None
    y=frame.copy(deep=True);y.index+=pd.Timedelta(days=1)
    if y.index[-1]>pd.Timestamp(_stamp(captured_at)):return None
    fin=daily.loc[pd.Timestamp(groups[0][0],tz='UTC'):frame.index[-1]].copy(deep=True)
    if not fin.index.equals(pd.date_range(groups[0][0],groups[-1][1],freq='D',tz='UTC')) or not fin.is_closed.eq(True).all():return None
    fin.index+=pd.Timedelta(days=1)
    if fin.index[-1]!=y.index[-1] or not y.is_closed.eq(True).all():return None
    rr,oo,_=_snapshot_exact(y,'W1')
    def sig(q,fr):
        z=q['zone'];return(q['method'],z.kind,tuple(int(fr.index.get_loc(t))for t in z.anchor_dates),float(z.zone_lower).hex(),float(z.zone_upper).hex(),z.created_idx,z.confirmed_idx)
    lookup={}
    for q in rr[0]:
        if q['method'] in ('trendline','channel'):lookup.setdefault(sig(q,y),[]).append(q)
    rows=[];arrays=_tr_atr(y)
    for q in root[0]:
        m=q['method'];z=q['zone']
        if m not in ('trendline','channel') or q['geometry'] is not True or q['anchor'] is not True:continue
        matches=lookup.get(sig(q,frame),[])
        if len(matches)!=1:continue
        v=matches[0];zz=v['zone']
        if v['geometry'] is not True or v['anchor'] is not True:continue
        a=audit_dynamic_role(y,zz,m)
        if a.state!='VERIFIED':continue
        try:model=_dynamic_model(y,zz,m,a,float(zz.zone_lower),float(zz.zone_upper))
        except (ValueError,TypeError,KeyError,IndexError,AttributeError):continue
        ids=[];same_side=[]
        for side,i,c,j,v,end in a.reaction_ledger:
            rx=Reaction(y.index[i],y.index[c],y.index[end],i,c,j,v,'CONFIRMED')
            eid=_verify_reaction(y,fin,replace(zz,kind=side),rx,arrays)
            if eid is None:break
            ids.append(eid)
            if side==z.kind:same_side.append((eid,v))
        if not ids or len(ids)!=len(a.reaction_ledger) or len(ids)!=len(set(ids)):continue
        key=('W1',digest((m,str(z.zone_id),str(z.zone_version),tuple(_stamp(t)for t in z.anchor_dates))))
        proof={'nominal_raw_sha256':digest(asdict(z)),'derived_raw_sha256':digest(asdict(zz)),
            'derived_audit_sha256':digest(asdict(a)),'model_sha256':digest(model),'nested_reaction_ids':ids,
            'nominal_higher_sha256':_frame_digest(frame)[1],'derived_higher_sha256':_frame_digest(y)[1],
            'derived_finer_sha256':_frame_digest(fin)[1]}
        rows.append({'key':key,'method':m,'zone':z,'model':model,'proof':proof,
                     'recognition_end':_stamp(y.index[a.known_idx]),'completed_end':_stamp(y.index[-1]),
                     'same_role_reactions':same_side if a.original_role==z.kind else []})
    if len({r['key'] for r in rows})!=len(rows):return None
    return rows


def refine_synthetic_weekly_dynamic(frame,root,narrow,*,daily,synthetic,instrument,source,captured_at,exact_rows=None):
    """Separate nested-D1 observed direction hypothesis only; never fusion membership."""
    if narrow.get('period')!='W1' or narrow.get('higher_frame_sha256')!=_frame_digest(frame)[1]:return None
    rows=exact_rows if exact_rows is not None else synthetic_weekly_dynamic_proofs(frame,root,daily=daily,synthetic=synthetic,instrument=instrument,source=source,captured_at=captured_at)
    if rows is None:return None
    rec={k:dict(v) for k,v in narrow['refined_receipts_in_memory'].items()};counts=Counter();proofs={}
    for row in rows:
        key=row['key'];z=row['zone'];m=row['method']
        if key not in rec or rec[key]['disposition']!='UNKNOWN':return None
        rec[key].update(disposition='VERIFIED_AUXILIARY',current_role=z.kind)
        proofs[key]={'nominal_receipt_sha256':digest(rec[key]),**row['proof']}
        counts[m]+=1
    graph=build_decision_influence_graph(rec,{}, {'W1':float(compute_indicators(frame).atr20_prev.iloc[-1])})
    if (graph['base_preserved'] is not True or set(graph['exclusions'])!=set(narrow['graph']['exclusions'])
        or not set(graph['component_by_member_role'])<=set(narrow['graph']['component_by_member_role'])):return None
    return {**narrow,'graph':graph,'dynamic_receipts_in_memory':rec,'dynamic_role_proofs_in_memory':proofs,'dynamic_nested_role_counts':dict(counts),'nested_role_binding_sha256':digest(sorted(proofs.items())),
            'prior_role_slots':len(narrow['graph']['component_by_member_role']),'new_role_slots':len(graph['component_by_member_role']),
            'dynamic_scope':'SYNTHETIC_D1_NESTED_W1_COMPLETE_END_CLOCK_DIRECTION_ONLY','formal_exclusions_added':0}


def refine_fib_detector_cutoff(frame,period,root,oracle,audits,narrow,*,members):
    """Separate detector-cutoff counterfactual, NOT frozen terminal-context eligibility.

    A TESTING horizontal parent can become valid later. Only at this exact
    prefix, no active nearby parent means the detector cannot emit a Fib
    projection. Retain all original oracle-only hypotheses and their UNKNOWN
    formal status; recompute a separate envelope conditional on detector
    cutoff, not a scientific exclusion or proof of actual fusion.
    """
    from math import fsum
    from src.production.structure import production_pivots
    if (period!='W1' or narrow.get('period')!=period or
        narrow.get('dynamic_scope')!='SYNTHETIC_D1_NESTED_W1_COMPLETE_END_CLOCK_DIRECTION_ONLY' or
        _frame_digest(frame)[1]!=narrow.get('higher_frame_sha256') or
        not isinstance(members,tuple) or not narrow.get('missing_keys')):
        return None
    raw,stats,_=root;_,points,exact=oracle
    if stats['horizontal']['detector_oracle_full_multiset_equal'] is not True:return None
    piv=production_pivots(frame,period)
    if len(piv)<2 or len(points)<2:return None
    p,q=points[-2:]
    if tuple((v.anchor_idx,v.kind,float(v.price).hex(),v.confirmed_idx) for v in piv[-2:])!=tuple((v[0],v[1],float(v[2]).hex(),v[3]) for v in (p,q)):return None
    if p[1]==q[1] or not 0<=p[0]<q[0]<len(frame) or max(p[3],q[3])>=len(frame):return None
    detector={};independent={}
    for k,l,h,anchors in exact['horizontal']:
        sig=_signature(k,l,h,anchors)
        if sig in independent:return None
        independent[sig]=(float(l),float(h))
    for row in raw:
        if row['method']!='horizontal':continue
        z=row['zone'];a=audits.get(z)
        if row['geometry'] is not True or row['anchor'] is not True or a is None:return None
        sig=_signature(a.original_kind,z.zone_lower,z.zone_upper,tuple(int(frame.index.get_loc(t))for t in z.anchor_dates))
        if sig in detector:return None
        detector[sig]=(z,a)
    if set(detector)!=set(independent):return None
    active_counts=Counter(str(z.zone_id)for z in members)
    h=list(map(float,frame.high));l=list(map(float,frame.low));c=list(map(float,frame.close))
    tr=[h[0]-l[0]]+[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1]))for i in range(1,len(frame))]
    if len(tr)<20:return None
    ia=fsum(tr[-20:])/20;da=float(compute_indicators(frame).atr20.iloc[-1])
    if not all(isfinite(v) and v>0 for v in (ia,da)):return None
    levels={_signature('unknown',q[2]+(p[2]-q[2])*r,q[2]+(p[2]-q[2])*r,(p[0],q[0]))for r in (.382,.5,.618,.786)}
    rec={k:dict(v)for k,v in narrow['dynamic_receipts_in_memory'].items()}
    proofs={};states=Counter()
    for k,lo,hi,anchors in exact['fibonacci']:
        sig=_signature(k,lo,hi,anchors);key=(period,digest(['ORACLE_ONLY_UNKNOWN_FIB_HYPOTHESIS',period,sig]))
        if key not in narrow['missing_keys']:continue
        if sig not in levels or lo!=hi or rec[key]['disposition']!='UNKNOWN':return None
        near_i={s for s,(a,b)in independent.items()if max(0.,a-lo,lo-b)<=.25*ia}
        near_d={s for s,(z,_)in detector.items()if max(0.,z.zone_lower-lo,lo-z.zone_upper)<=.25*da}
        if not near_i or near_i!=near_d:return None
        local=[]
        for s in sorted(near_i):
            z,a=detector[s];parent=(period,digest(('horizontal',str(z.zone_id),str(z.zone_version),tuple(_stamp(t)for t in z.anchor_dates))))
            if (z.active is not False or active_counts[str(z.zone_id)] or a.state!='MATCH' or
                z.role_status!=a.expected_status or rec[parent]['disposition']!='EXCLUDED_THIS_CUTOFF'):
                return None
            local.append((parent,a.expected_status))
        if not all(state in ('TESTING','FAILED_BREAK','CONVERSION_EXPIRED','CONVERSION_PENDING')for _,state in local):return None
        states.update(state for _,state in local)
        proofs[key]=tuple(local)
        rec[key]['disposition']='EXCLUDED_THIS_CUTOFF'
    if set(proofs)!=set(narrow['missing_keys']):return None
    graph=build_decision_influence_graph(rec,{}, {period:float(compute_indicators(frame).atr20_prev.iloc[-1])})
    if (not graph['base_preserved'] or set(graph['exclusions'])!=set(narrow['graph']['exclusions'])|set(proofs)
        or not set(graph['component_by_member_role'])<=set(narrow['graph']['component_by_member_role'])):return None
    return {**narrow,'graph':graph,'cutoff_fib_context_count':len(proofs),'nearby_parent_status_counts':dict(states),
            'cutoff_fib_context_sha256':digest(sorted(proofs.items())),
            'cutoff_fib_prior_role_slots':len(narrow['graph']['component_by_member_role']),
            'cutoff_fib_new_role_slots':len(graph['component_by_member_role']),
            'frozen_terminal_context_eligibility':'UNKNOWN_UNCHANGED','formal_exclusions_added':0,
            'fib_scope':'COUNTERFACTUAL_EXACT_PREFIX_DETECTOR_ACTIVE_PARENT_GATE_ONLY'}


def conditional_dynamic_reference(path,side,narrow,*,reference_sha256):
    """Nearest observed W1 dynamic point conditional on exact current role.

    Original raw horizontal reference is retained unchanged. Candidate target,
    global first obstacle and RR are not granted, even when a closer dynamic
    point is independently proved. Unresolved component bounds remain visible.
    """
    entry=path.get('reference_entry'); edge=path.get('nearest_known_edge')
    if side not in ('long','short') or not _valid(entry,entry) or not _valid(edge,edge):return None
    if (narrow.get('period')!='W1'
        or narrow.get('dynamic_scope')!='SYNTHETIC_D1_NESTED_W1_COMPLETE_END_CLOCK_DIRECTION_ONLY'
        or narrow.get('nested_role_binding_sha256')!=digest(sorted(narrow.get('dynamic_role_proofs_in_memory',{}).items()))):return None
    sign=1 if side=='long'else -1
    limit=sign*(edge-entry)
    if limit<=0:return None
    wanted='resistance' if side=='long'else 'support'
    dyn=[]
    for key,proof in narrow['dynamic_role_proofs_in_memory'].items():
        r=narrow['dynamic_receipts_in_memory'].get(key)
        if (r is None or r['method'] not in ('trendline','channel') or r['disposition']!='VERIFIED_AUXILIARY'
            or proof['nominal_higher_sha256']!=narrow['higher_frame_sha256'] or proof.get('nominal_receipt_sha256')!=digest(r) or r['geometry'][0]!=r['geometry'][1]
            or not _valid(*r['geometry'])):return None
        if r['current_role']!=wanted:continue
        point=r['geometry'][0]
        distance=sign*(point-entry)
        if 0<=distance<=limit:dyn.append((distance,point,r['method'],key))
    nearest=min((v[0]for v in dyn),default=None)
    current_edge=next((v[1]for v in dyn if v[0]==nearest),edge)
    envelope=audit(entry,side,current_edge,narrow) if nearest!=0 else None
    # Use the exact buffer and protection already bound to this path.
    # At most a conditional gross ceiling if the observed W1 point constrains
    # reward; an unknown closer component or role may invalidate that scenario.
    upper=None;buffered=None
    stop=path.get('reference_stop');old_target=path.get('known_subset_buffered_target')
    from src.production.costs import gross_rr
    if _valid(stop,stop) and _valid(old_target,old_target):
        old_rr=gross_rr(entry,stop,old_target,side)
        if old_rr is not None and old_rr==path.get('gross_scenario_RR') and abs(entry-stop)==path.get('risk_distance'):
            b=sign*(edge-old_target)
            if b>0 and nearest!=0:
                point=current_edge-sign*b
                rr=gross_rr(entry,stop,point,side)
                if rr is not None and rr<=old_rr:buffered=point;upper=rr
    out={'schema':'GDT_SYNTHETIC_W1_DYNAMIC_CONDITIONAL_REFERENCE_V1','M5':'LOCKED',
        'scope':'CURRENT_NESTED_D1_DYNAMIC_BOUNDARY_NOT_EFFECTIVE_OBSTACLE',
        'reference_sha256':reference_sha256,'higher_frame_sha256':narrow['higher_frame_sha256'],
        'nested_role_binding_sha256':narrow['nested_role_binding_sha256'],
        'path':path['path'],'original_observed_edge':edge,'conditional_nearest_observed_point':current_edge,
        'nearer_or_tied_dynamic_count':len(dyn),'nearest_dynamic_methods':sorted({v[2]for v in dyn if v[0]==nearest}),
        'nearest_dynamic_member_keys':sorted(v[3]for v in dyn if v[0]==nearest),
        'conditional_component_lower_distance':None if envelope is None else envelope['possible_component_distance_lower_bound'],
        'overlap':nearest==0,'conditional_buffered_price_ceiling':buffered,'conditional_gross_RR_ceiling':upper,
        'unknown_nearer_possible':True,'global_first_obstacle':None,'effective_target':None,
        'gross_RR':None,'net_RR':None,'actual_fill':None,'formal':None,'score_authority':False}
    out['receipt_sha256']=digest(out)
    return out
