"""Source-bound H4 horizontal and exact native dynamic obstacle advisory at a D1 nominal completion.

Never a cross-period fusion certificate, forecast of future H4 boundaries,
formal target or scoring input. Preserve existing unknown/nearer precedence.
"""
from collections import Counter
from datetime import timedelta
import pandas as pd
from src.collectors import hybrid_twelve_current as intake
from .hybrid_current_kernel import _frame_digest
from .hybrid_math import _snapshot_exact,_role_row,_stamp,digest
from .hybrid_higher_obstacles import _path_references

def prefix(daily,h4,analysis_at):
    f=daily['frame'];g=h4['frame']
    if (daily['asset']!=h4['asset'] or daily['period']!='D1' or h4['period']!='H4'
        or any(_frame_digest(s['frame'])[1]!=s['frame_sha256'] or not s['receipt_sha256s']
               or pd.Timestamp(s['captured_at'])>pd.Timestamp(analysis_at) for s in (daily,h4))):
        raise ValueError('H4_AUX_SOURCE')
    end=f.index[-1]+pd.Timedelta(days=1)
    if end+pd.Timedelta(minutes=2)>pd.Timestamp(daily['captured_at']):raise ValueError('H4_AUX_D1_COMPLETION')
    x=g.loc[[intake._h4_completion_floor(t.to_pydatetime())<=end for t in g.index]].iloc[-250:].copy()
    if len(x)!=250 or not x.is_closed.eq(True).all():raise ValueError('H4_AUX_PREFIX')
    wall=x.index.tz_convert('Australia/Sydney').tz_localize(None)
    if any(t.hour%4!=3 or t.minute or t.second for t in wall) or any(b-a!=pd.Timedelta(hours=4) for a,b in zip(wall,wall[1:])):raise ValueError('H4_AUX_GRID')
    # Require the freshest completed nominal slot, not a stale prefix.
    if not pd.Timedelta(0)<=end-intake._h4_completion_floor(x.index[-1].to_pydatetime())<pd.Timedelta(hours=4):
        raise ValueError('H4_AUX_STALE')
    return x,end

def dynamic_at_completion(x,end,*,asset,captured_at,root_snapshot):
    """Existing native H4 role/recognition proof, only aligned completed cutoff.

    No fractional projection into an unclosed H4 bar; the frozen model's
    last-index projection is the completed member at this exact nominal end.
    """
    from .hybrid_g3456_kernel import PrefixCache,Scope
    from .hybrid_nonhorizontal_roles import dynamic_roles_at,_proof
    from .hybrid_nonhorizontal_candidates import _proof_bound,project,role_key
    if intake._h4_completion_floor(x.index[-1].to_pydatetime())!=end:
        return [],{'DYNAMIC_NOMINAL_CUTOFF_NOT_ALIGNED':1}
    cache=PrefixCache(x,Scope(asset,intake.PROVIDER,'H4',captured_at,_frame_digest(x)[1]))
    k=len(x)-1;cache.cache[k]=root_snapshot
    rows,counts,_=dynamic_roles_at(cache,k,synthetic=False)
    raw=root_snapshot[0][0]
    # §29.1 and existing hybrid_seven_obstacle_inventory distinguish
    # horizontal >=3 stars from independently audited line/channel roles.
    # Do not invent a new star filter for dynamic obstacles.
    by_key={}
    for q in raw:
        z=q['zone'];identity=(q['method'],str(z.zone_id),str(z.zone_version),tuple(_stamp(t)for t in z.anchor_dates))
        by_key.setdefault(identity,[]).append(q)
    proof_keys=Counter((p.method,p.zone_id,p.zone_version,p.anchor_labels)for p in rows)
    known=[]
    for role in rows:
        identity=(role.method,role.zone_id,role.zone_version,role.anchor_labels);matches=by_key.get(identity,[])
        if len(matches)!=1 or proof_keys[identity]!=1 or not _proof_bound(role,cache,k) or role.projection_model is None:
            continue
        q=matches[0];z=q['zone'];bounds=project(role,k)
        if (q['geometry'] is not True or q['anchor'] is not True or role.role!=z.kind
            or tuple(bounds)!=role.bounds or bounds[0]!=bounds[1]
            or tuple(float(v).hex()for v in bounds)!=(float(z.zone_lower).hex(),float(z.zone_upper).hex())
            or role.proof_id!=_proof(cache.scope,x,z,role.method,role.role,pd.Timestamp(role.modeled_at),role.reaction_ids,dict(role.projection_model)).proof_id):continue
        known.append({'period':'H4','method':role.method,'role':role.role,'bounds':list(bounds),
                      'identity':role_key(role),'projected_at':_stamp(end),
                      'nested_proof_sha256':role.proof_id})
    return known,counts



def auxiliary_at_completion(x,end,*,asset,captured_at,root_snapshot):
    """Audit §13.2 and §12.3 source-bound current nominal auxiliary roles.

    §29.1 density can be an independently audited obstacle; transport the
    original frozen formation identity (derived nominal bar-end clock).
    Impulse-origin and Fibonacci remain fusion auxiliaries, never independent
    obstacles here. No formal role authority or historical availability.
    """
    from .hybrid_g3456_kernel import PrefixCache,Scope
    from .hybrid_nonhorizontal_roles import impulse_current,_proof
    from .hybrid_nonhorizontal_candidates import _proof_bound,role_key
    from .hybrid_density_roles import density_roles_at,_derived_zone
    if intake._h4_completion_floor(x.index[-1].to_pydatetime())!=end:
        return [],{'AUX_NOMINAL_CUTOFF_NOT_ALIGNED':1}
    cache=PrefixCache(x,Scope(asset,intake.PROVIDER,'H4',captured_at,_frame_digest(x)[1]))
    k=len(x)-1;cache.cache[k]=root_snapshot
    impulse,icounts,_=impulse_current(x,cache.scope,synthetic=False)
    counts=Counter(icounts)
    counts['IMPULSE_ROLE_PROVED_FUSION_ONLY']=sum(_proof_bound(p,cache,k)for p in impulse)
    density,dcounts=density_roles_at(cache,k,synthetic=False);counts.update(dcounts)
    by_key={}
    for idx in range(max(20,len(x)-31),k-3):
        for item in cache.root(idx)[0][0]:
            z=item['zone']
            if (item['method']!='density' or item['geometry'] is not True or item['anchor'] is not True
                or z.kind!='unknown' or z.created_idx!=idx or z.confirmed_idx!=idx):continue
            dz=_derived_zone(z,pd.Timedelta(hours=4))
            key=(str(dz.zone_id),str(dz.zone_version),tuple(_stamp(t)for t in dz.anchor_dates))
            by_key.setdefault(key,[]).append(dz)
    known=[];duplicate=Counter((p.zone_id,p.zone_version,p.anchor_labels)for p in density)
    for p in density:
        key=(p.zone_id,p.zone_version,p.anchor_labels);matched=by_key.get(key,[])
        if (p.method!='density' or p.anchor_label_clock!='DERIVED_NOMINAL_END' or p.projection_model is not None
            or len(matched)!=1 or duplicate[key]!=1 or not _proof_bound(p,cache,k)):
            counts['DENSITY_AUX_BOUNDARY_IDENTITY_UNPROVED']+=1;continue
        z=matched[0]
        if (tuple(float(v).hex()for v in p.bounds)!=(float(z.zone_lower).hex(),float(z.zone_upper).hex())
            or p.proof_id!=_proof(cache.scope,x,z,'density',p.role,p.modeled_at,p.reaction_ids,None,source_label=_stamp(x.index[-1])).proof_id):
            counts['DENSITY_AUX_REACTION_TRANSPORT_UNPROVED']+=1;continue
        # No star gate for independently audited density. The original
        # §12.3 proof is still conditional, not a complete obstacle universe.
        known.append({'period':'H4','method':'density','role':p.role,'bounds':list(p.bounds),'identity':role_key(p)})
        counts['DENSITY_AUX_BOUNDARY_PROVED']+=1
    return known,dict(counts)

def compare(daily,h4,details,*,analysis_at):
    x,end=prefix(daily,h4,analysis_at)
    root_snapshot=_snapshot_exact(x,'H4');root,oracle,audits=root_snapshot;raw,stats,_=root
    unique=Counter((q['method'],str(q['zone'].zone_id),str(q['zone'].zone_version),tuple(_stamp(t) for t in q['zone'].anchor_dates)) for q in raw)
    known=[]
    for q in raw:
        if q['method']!='horizontal':continue
        z=q['zone'];key=('horizontal',str(z.zone_id),str(z.zone_version),tuple(_stamp(t)for t in z.anchor_dates))
        if unique[key]!=1 or z.zone_stars<3:continue
        v,_=_role_row(q,audits.get(z),oracle[2],x)
        if v is not None:known.append({'period':'H4','method':'horizontal','role':v['role_kind'],'bounds':[float(z.zone_lower),float(z.zone_upper)],'identity':key})
    horizontal=known
    dynamic,dynamic_counts=dynamic_at_completion(x,end,asset=h4['asset'],captured_at=h4['captured_at'],root_snapshot=root_snapshot)
    prior_h4=horizontal+dynamic
    density,aux_counts=auxiliary_at_completion(x,end,asset=h4['asset'],captured_at=h4['captured_at'],root_snapshot=root_snapshot)
    known=prior_h4+density
    f=daily['frame'];h=_frame_digest(f.iloc[-250:])[1]
    evidence={'source_daily_frame_sha256':daily['frame_sha256'],'source_receipts_sha256':digest(daily['receipt_sha256s']),'evaluation_last_daily':f.index[-1].date().isoformat()}
    out={};counts=Counter()
    for d in details:
        if (d.get('roster_asset_id')!=daily['asset'] or d.get('strategy')not in ('PA','G1','G2') or d.get('execution_period')!='D1'
            or d.get('source')!=intake.PROVIDER or _stamp(d['current_market_label'])!=_stamp(f.index[-1])
            or _stamp(d['actual_capture_at'])!=_stamp(daily['captured_at'])
            or d.get('snapshot_id')!=digest([d['instrument_id'],d['source'],'D1',daily['captured_at'],h])):
            raise ValueError('H4_AUX_CANDIDATE')
        a=_path_references(d,known,evidence,h)
        baseline=_path_references(d,prior_h4,evidence,h)
        horizontal_baseline=_path_references(d,horizontal,evidence,h)
        if a is None or baseline is None or horizontal_baseline is None:continue
        old=(d.get('higher_obstacle_diagnostic')or {}).get('known_combined_layout_paths')
        if not isinstance(old,dict) or old.get('reference_sha256')!=digest({k:v for k,v in old.items()if k!='reference_sha256'}) or any(old.get(k)!=a.get(k) for k in ('candidate_id','snapshot_id','local_reference_sha256','plan_sha256')):continue
        pairs=[]
        for p,q,b,hb in zip(old['paths'],a['paths'],baseline['paths'],horizontal_baseline['paths'],strict=True):
            if any(p[k]!=q[k] for k in ('path','reference_entry','reference_stop')):raise ValueError('H4_AUX_PATH')
            # Advisory can shrink a previously known conditional target or
            # withhold it on overlap/tie. Never fill an old unknown.
            prior=p['gross_scenario_RR'];aux=q['gross_scenario_RR'];changed=None;target=None;state='UNCHANGED_OR_UNPROVED'
            if prior is None:state='PRIOR_UNKNOWN_RETAINED'
            elif q['status']=='KNOWN_COMBINED_OVERLAP_OR_TIE_NO_SCENARIO':state='H4_OVERLAP_OR_TIE_WITHHOLDS_REFERENCE'
            elif 'H4' in q['nearest_known_periods'] and aux is not None and aux<prior:
                state='H4_NEARER_CONDITIONAL_REFERENCE';changed=aux;target=q['known_subset_buffered_target']
            elif 'H4' in q['nearest_known_periods'] and q['status']=='NEAREST_EDGE_NO_POSITIVE_BUFFERED_REWARD':
                state='H4_EDGE_NO_POSITIVE_BUFFERED_SPACE'
            # A prior horizontal overlap or no positive buffered space cannot
            # acquire a better target when dynamic evidence is appended.
            if prior is not None and any(v['status']=='KNOWN_COMBINED_OVERLAP_OR_TIE_NO_SCENARIO' for v in (b,hb)):
                state='H4_OVERLAP_OR_TIE_WITHHOLDS_REFERENCE';changed=target=None
            elif prior is not None and any('H4' in v['nearest_known_periods'] and v['status']=='NEAREST_EDGE_NO_POSITIVE_BUFFERED_REWARD' for v in (b,hb)):
                state='H4_EDGE_NO_POSITIVE_BUFFERED_SPACE';changed=target=None
            if changed is not None and any(v['gross_scenario_RR'] is not None and changed>v['gross_scenario_RR'] for v in (b,hb)):
                raise ValueError('H4_DYNAMIC_AUX_CAPACITY_INCREASE')
            counts[state]+=1
            pairs.append({'path':p['path'],'status':state,'previous_conditional_gross_RR':prior,
                          'lower_conditional_gross_RR':changed,'lower_conditional_buffered_target':target,
                          'reference_entry':p['reference_entry'],'reference_stop':p['reference_stop'],
                          'H4_dynamic_nearer':bool('H4' in q['nearest_known_periods'] and set(q['nearest_known_methods'])&{'trendline','channel'} and q!=hb),
                          'conditional_dynamic_recheck_required':bool(q.get('future_projection_must_be_rechecked')),
                          'H4_dynamic_role_receipts':q.get('nearest_projected_role_receipts',[]),
                          'H4_density_nearer':bool('H4' in q['nearest_known_periods'] and 'density' in q['nearest_known_methods'] and q!=b)})
        out[d['candidate_id']]={'schema':'GDT_PRIVATE_H4_AUX_OBSTACLE_ADVISORY_V2','prior_reference_sha256':old['reference_sha256'],'snapshot_id':d['snapshot_id'],'candidate_id':d['candidate_id'],
            'H4_prefix_sha256':_frame_digest(x)[1],'H4_receipts_sha256':digest(h4['receipt_sha256s']),'H4_nominal_cutoff':_stamp(end),
            'paths':pairs,'formal':None,'score_authority':False,'global_first_obstacle':None,'historical_actual_known_at':None,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
        out[d['candidate_id']]['advisory_sha256']=digest(out[d['candidate_id']])
    return {'known_H4_horizontal_roles':len(horizontal),'known_H4_dynamic_roles':dict(Counter(i['method'] for i in dynamic)),'dynamic_role_audit_counts':dynamic_counts,'auxiliary_role_audit_counts':aux_counts,'known_H4_density_roles':len(density),'counts':dict(counts),'candidates':len(details),'evaluated_candidates':len(out)},out

def display(detail):
    q=detail.get('h4_aux_obstacle_advisory')
    if not isinstance(q,dict) or q.get('schema') not in ('GDT_PRIVATE_H4_AUX_OBSTACLE_ADVISORY_V1','GDT_PRIVATE_H4_AUX_OBSTACLE_ADVISORY_V2'):return None
    if (q.get('advisory_sha256')!=digest({k:v for k,v in q.items() if k!='advisory_sha256'})
        or any(q.get(k)!=detail.get(k) for k in ('candidate_id','snapshot_id'))
        or q.get('score_authority') is not False or q.get('M5')!='LOCKED'
        or q.get('publication')!='BLOCKED_PRIVATE_ONLY'
        or any(q.get(k) is not None for k in ('formal','global_first_obstacle','historical_actual_known_at'))):return None
    return q['paths']
