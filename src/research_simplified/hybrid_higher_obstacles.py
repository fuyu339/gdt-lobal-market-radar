"""Current cross-period known obstacle diagnostics from admitted D1 owner.

Uses the already held D1 source and exact complete-group aggregation. One
independent geometry/role snapshot per higher period, then all candidate
queries share it. No native label/vintage, cross-period fusion or target grant.
"""
from datetime import date,timedelta
from collections import Counter
from math import isfinite
import pandas as pd
from .hybrid_current_kernel import _frame_digest
from .hybrid_higher_context import WINDOWS,FORMAL_MINIMUM,POST_V2,_groups,_suffix,_aggregate,_period_bounds
from .hybrid_math import _stamp,digest,_snapshot_exact,_role_row
from src.indicators import compute_indicators
from src.production.structure.calculation import METHODS

def _pos(x):return type(x)in(int,float)and isfinite(x)and x>0

def _e1_combined_signal_close(detail,local,known,q,stop,*,plan=None):
    """Combine independently audited role edges at the E1 signal close.

    No first execution quote, actual entry, global obstacle or RR. An
    unresolved local overlap/tie cannot be bypassed by a higher known edge.
    """
    e1=local.get('e1_signal_close_reference')
    if not isinstance(e1,dict):return None
    from .hybrid_conditional_plan import _owned
    from .hybrid_known_seven_path_reference import _e1_signal_close_reference,_e1_close_obstacle_conflicts
    side=detail['direction'];sign=1 if side=='long' else -1
    anchor=e1.get('signal_close_anchor')
    expected=_e1_signal_close_reference(detail,_owned(detail),[],q,stop)
    if expected is None or any(e1.get(k)!=v for k,v in expected.items() if k not in ('status','nearest_known_raw_method','nearest_known_raw_edge','known_subset_buffered_target')):
        raise ValueError('HIGHER_E1_CLOSE_BINDING')
    result={**expected,'scope':'SIGNAL_CLOSE_FROZEN_COMBINED_KNOWN_ROLE_SUBSET_NOT_ENTRY_QUOTE',
            'nearest_known_periods':[],'nearest_known_methods':[]}
    status=e1['status'];choices=[]
    if status in ('KNOWN_ROLE_OVERLAP_OR_TIE_NO_TARGET','NO_KNOWN_ROLE_EDGE_WITHIN_SIGNAL_4ATR','CLOSE_BOUND_EDGE_DISCREPANCY_NO_TARGET') and any(e1.get(k) is not None for k in ('nearest_known_raw_edge','nearest_known_raw_method','known_subset_buffered_target')):
        raise ValueError('HIGHER_E1_LOCAL_STATUS_PAYLOAD')
    if status=='KNOWN_ROLE_OVERLAP_OR_TIE_NO_TARGET':
        result['status']='LOCAL_OVERLAP_OR_TIE_REMAINS_UNKNOWN';return result
    if status in ('CONDITIONAL_SIGNAL_CLOSE_KNOWN_ROLE_SUBSET_TARGET_ONLY','NEAREST_EDGE_NO_POSITIVE_BUFFERED_SPACE_FROM_SIGNAL_CLOSE'):
        edge=e1['nearest_known_raw_edge'];d=sign*(edge-anchor);m=e1['nearest_known_raw_method']
        target=edge-sign*q['target_buffer']
        if not _pos(edge) or not 0<d<=4*q['atr_prior'] or m not in ('horizontal','trendline','channel','density') or e1['known_subset_buffered_target']!=(target if _pos(target) and sign*(target-anchor)>0 else None):
            raise ValueError('HIGHER_E1_LOCAL_EDGE')
        if (e1.get('future_projection_must_be_rechecked') is True)!=(m in ('trendline','channel')):
            raise ValueError('HIGHER_E1_LOCAL_PROJECTION')
        choices.append((d,edge,detail['execution_period'],m,None))
    elif status=='CLOSE_BOUND_EDGE_DISCREPANCY_NO_TARGET':
        if not isinstance(plan,dict) or not _e1_close_obstacle_conflicts(plan.get('known_local_obstacle'),anchor,side,q['atr_prior'],None):
            raise ValueError('HIGHER_E1_CLOSE_DISCREPANCY_BINDING')
    elif status!='NO_KNOWN_ROLE_EDGE_WITHIN_SIGNAL_4ATR':raise ValueError('HIGHER_E1_LOCAL_STATUS')
    desired='resistance' if sign==1 else 'support'
    for v in known:
        if v['role']!=desired and not (v.get('method')=='density' and v.get('role')=='both'):continue
        lo,hi=v['bounds'];edge=lo if sign==1 else hi
        if hi<anchor if sign==1 else lo>anchor:continue
        d=max(0.,sign*(edge-anchor))
        if d<=4*q['atr_prior']:choices.append((d,edge,v['period'],v['method'],
            {k:v[k] for k in ('identity','projected_at','nested_proof_sha256')} if 'projected_at'in v else None))
    distance=min((z[0] for z in choices),default=None)
    if isinstance(plan,dict) and _e1_close_obstacle_conflicts(plan.get('known_local_obstacle'),anchor,side,q['atr_prior'],distance,
            recovery=status=='CLOSE_BOUND_EDGE_DISCREPANCY_NO_TARGET'):
        result['status']='LOCAL_CLOSE_EDGE_DISCREPANCY_REMAINS_UNKNOWN';return result
    if not choices:return result
    near=[z for z in choices if z[0]==distance]
    if distance==0 or len({z[1] for z in near})!=1 or len({z[2] for z in near})!=len(near):
        result['status']='KNOWN_COMBINED_OVERLAP_OR_TIE_NO_TARGET';return result
    edge=near[0][1];target=edge-sign*q['target_buffer']
    result.update(status='NEAREST_EDGE_NO_POSITIVE_BUFFERED_SPACE_FROM_SIGNAL_CLOSE',nearest_known_raw_edge=edge,
                  nearest_known_periods=sorted({z[2] for z in near}),nearest_known_methods=sorted({z[3] for z in near}))
    if any(v[4] is not None for v in near):
        result['nearest_projected_role_receipts']=[v[4] for v in near if v[4] is not None]
    if any(v[3] in ('trendline','channel') for v in near):
        result['future_projection_must_be_rechecked']=True
    if _pos(target) and sign*(target-anchor)>0:
        result.update(status='CONDITIONAL_SIGNAL_CLOSE_COMBINED_KNOWN_SUBSET_TARGET_ONLY',known_subset_buffered_target=target)
    return result


def _path_references(detail,known,out,execution_frame_sha):
    """Exact stage entry paths across causal higher horizontal observations and bound local subset. No global target or score authority."""
    from .hybrid_conditional_plan import build,_owned
    from .hybrid_known_seven_path_reference import _stage_basis,exclusive_pa_ranges,_missing_nearer_close_edge
    from src.production.costs import gross_rr
    local=detail.get('known_seven_path_reference')
    if not isinstance(local,dict):return None
    if (local.get('schema')!='GDT_PRIVATE_KNOWN_SEVEN_PATH_REFERENCES_V1'
        or local.get('reference_sha256')!=digest({k:v for k,v in local.items()if k!='reference_sha256'})
        or local.get('candidate_id')!=detail['candidate_id'] or local.get('snapshot_id')!=detail['snapshot_id']
        or local.get('source_frame_sha256')!=execution_frame_sha or local.get('M5')!='LOCKED'
        or local.get('publication')!='BLOCKED_PRIVATE_ONLY' or local.get('score_authority') is not False
        or local.get('global_first_obstacle') is not None or local.get('net_RR') is not None
        or local.get('unknown_nearer_possible') is not True):raise ValueError('HIGHER_PATH_LOCAL_BINDING')
    p=build(detail)
    if p!=detail.get('conditional_plan') or local.get('plan_sha256')!=p['plan_sha256']:
        raise ValueError('HIGHER_PATH_PLAN_BINDING')
    basis=_stage_basis(detail,p)
    if basis is None:
        if local.get('paths'):raise ValueError('HIGHER_PATH_STAGE_BASIS')
        return None
    owned=_owned(detail)
    if {t['observation_material'].get('source_frame_sha256')for ts in owned.values()for t in ts}!={execution_frame_sha}:
        raise ValueError('HIGHER_PATH_EXECUTION_FRAME')
    q,stop,paths=basis;side=detail['direction'];sign=1 if side=='long'else -1
    local_paths=local.get('paths')
    if not isinstance(local_paths,list)or len(local_paths)!=len(paths):
        raise ValueError('HIGHER_PATH_STAGE_CARDINALITY')
    desired='resistance'if side=='long'else'support'
    result={'schema':'GDT_PRIVATE_CROSS_PERIOD_KNOWN_LAYOUT_PATHS_V1','candidate_id':detail['candidate_id'],
            'snapshot_id':detail['snapshot_id'],'execution_frame_sha256':execution_frame_sha,
            'daily_frame_sha256':out['source_daily_frame_sha256'],'daily_receipts_sha256':out['source_receipts_sha256'],
            'evaluation_last_daily':out['evaluation_last_daily'],'plan_sha256':p['plan_sha256'],
            'local_reference_sha256':local['reference_sha256'],'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
            'unknown_nearer_possible':True,'global_first_obstacle':None,'effective_target':None,
            'net_RR':None,'actual_fill':None,'formal':None,'score_authority':False,'paths':[]}
    for path,l in zip(paths,local_paths,strict=True):
        entry=path['reference_price'];risk=abs(entry-stop)
        if (l.get('path')!=path['path'] or l.get('reference_entry')!=entry or l.get('reference_stop')!=stop
            or l.get('risk_distance')!=risk):raise ValueError('HIGHER_PATH_LOCAL_ENTRY_BINDING')
        status=l.get('status');choices=[]
        r={'path':path['path'],'reference_entry':entry,'reference_stop':stop,'risk_distance':risk,
           'stop_basis':l.get('stop_basis'),'status':'NO_KNOWN_COMBINED_EDGE_WITHIN_STAGE_4ATR',
           'nearest_known_edge':None,'nearest_known_periods':[],'nearest_known_methods':[],
           'known_subset_buffered_target':None,'gross_scenario_RR':None}
        if l.get('stop_basis')!=('PROVISIONAL_EARLY_G12' if detail['strategy'] in ('G1','G2') else 'CONDITIONAL_MODEL_STOP'):
            raise ValueError('HIGHER_PATH_LOCAL_STOP_BASIS')
        if status in ('KNOWN_ROLE_OVERLAP_OR_TIE_NO_SCENARIO','NO_KNOWN_ROLE_EDGE_WITHIN_4ATR','CLOSE_BOUND_NEARER_EDGE_MISSING_NO_SCENARIO') and any(
            l.get(k) is not None for k in ('nearest_known_raw_method','nearest_known_raw_edge','nearest_role_proof_id','known_subset_buffered_target','gross_scenario_RR')):
            raise ValueError('HIGHER_PATH_LOCAL_STATUS_PAYLOAD')
        if status=='KNOWN_ROLE_OVERLAP_OR_TIE_NO_SCENARIO':
            r['status']='LOCAL_OVERLAP_OR_TIE_REMAINS_UNKNOWN'
            result['paths'].append(r);continue
        if status in ('CONDITIONAL_KNOWN_ROLE_SUBSET_IF_RETAINED','NEAREST_EDGE_NO_POSITIVE_BUFFERED_REWARD'):
            e=l.get('nearest_known_raw_edge')
            if (not _pos(e)or not 0<sign*(e-entry)<=4*q['atr_prior']
                or l.get('nearest_known_raw_method') not in ('horizontal','trendline','channel','density')):
                raise ValueError('HIGHER_PATH_LOCAL_EDGE_BINDING')
            expected_target=e-sign*q['target_buffer'];expected_rr=gross_rr(entry,stop,expected_target,side)
            if (status=='CONDITIONAL_KNOWN_ROLE_SUBSET_IF_RETAINED' and (expected_rr is None
                or l.get('gross_scenario_RR')!=expected_rr or l.get('known_subset_buffered_target')!=expected_target)) or (
                status=='NEAREST_EDGE_NO_POSITIVE_BUFFERED_REWARD' and (expected_rr is not None
                or l.get('known_subset_buffered_target') is not None or l.get('gross_scenario_RR') is not None)):
                raise ValueError('HIGHER_PATH_LOCAL_RR_BINDING')
            choices.append((sign*(e-entry),e,detail['execution_period'],l['nearest_known_raw_method'],None))
        elif status not in ('NO_KNOWN_ROLE_EDGE_WITHIN_4ATR','CLOSE_BOUND_NEARER_EDGE_MISSING_NO_SCENARIO'):
            raise ValueError('HIGHER_PATH_LOCAL_STATUS')
        for v in known:
            if v['role']!=desired and not (v.get('method')=='density' and v.get('role')=='both'):continue
            lo,hi=v['bounds'];e=lo if sign==1 else hi
            if hi<entry if sign==1 else lo>entry:continue
            distance=max(0.,sign*(e-entry))
            if distance<=4*q['atr_prior']:choices.append((distance,e,v['period'],v['method'],
                {k:v[k] for k in ('identity','projected_at','nested_proof_sha256')} if 'projected_at'in v else None))
        closest=min((v[0]for v in choices),default=None)
        if status=='CLOSE_BOUND_NEARER_EDGE_MISSING_NO_SCENARIO' and _missing_nearer_close_edge(
            p,entry,sign,q['atr_prior'],closest,current_close=detail.get('reference_current_close'),recovery=True):
            r['status']='LOCAL_CLOSE_EDGE_DISCREPANCY_REMAINS_UNKNOWN'
        elif choices:
            distance=min(v[0]for v in choices);near=[v for v in choices if v[0]==distance]
            if distance==0 or len({v[1]for v in near})!=1 or len({v[2]for v in near})!=len(near):
                r['status']='KNOWN_COMBINED_OVERLAP_OR_TIE_NO_SCENARIO'
            else:
                edge=near[0][1];target=edge-sign*q['target_buffer'];rr=gross_rr(entry,stop,target,side)
                r.update(status='CONDITIONAL_COMBINED_KNOWN_SUBSET_IF_RETAINED'if rr is not None else'NEAREST_EDGE_NO_POSITIVE_BUFFERED_REWARD',
                         nearest_known_edge=edge,nearest_known_periods=sorted({v[2]for v in near}),nearest_known_methods=sorted({v[3]for v in near}))
                if any(v[4]is not None for v in near):
                    r.update(nearest_projected_role_receipts=[v[4] for v in near if v[4]is not None],future_projection_must_be_rechecked=True)
                # G1/G2 conditional watch paths also use current geometry,
                # whether the entry itself or the retained first obstacle
                # is dynamic. The replay/report requires this flag for all.
                if path.get('future_projection_must_be_rechecked') or any(v[3] in ('trendline','channel') for v in near):
                    r['future_projection_must_be_rechecked']=True
                if rr is not None:r.update(known_subset_buffered_target=target,gross_scenario_RR=rr)
        result['paths'].append(r)
    if detail.get('strategy')=='PA':
        e1=_e1_combined_signal_close(detail,local,known,q,stop,plan=p)
        if e1 is not None:result['e1_signal_close_reference']=e1
        pairs=exclusive_pa_ranges(p,result['paths'],side,verified_status='CONDITIONAL_COMBINED_KNOWN_SUBSET_IF_RETAINED')
        if pairs:result['exclusive_pa_ranges']=pairs
    result['reference_sha256']=digest(result)
    return result


def evaluate(daily,*,asset,instrument,source,execution_period,execution_frame,execution_frame_sha,
             execution_capture_at,analysis_at,details,synthetic,retain_inventory=False,v2_neutral_density=False):
    if daily.get('asset')!=asset or daily.get('period')!='D1' or execution_period not in ('D1','H4'):
        raise ValueError('HIGHER_OBSTACLE_OWNER_SCOPE')
    f=daily['frame'];cap=pd.Timestamp(_stamp(daily['captured_at']));excap=pd.Timestamp(_stamp(execution_capture_at));now=pd.Timestamp(_stamp(analysis_at))
    if _frame_digest(f)[1]!=daily['frame_sha256']or _frame_digest(execution_frame)[1]!=execution_frame_sha or cap>now or excap>now or(execution_period=='D1'and cap!=excap):raise ValueError('HIGHER_OBSTACLE_FRAME_CAPTURE')
    if execution_period=='D1'and _frame_digest(f.loc[execution_frame.index])[1]!=execution_frame_sha:raise ValueError('HIGHER_OBSTACLE_D1_SOURCE_PARITY')
    receipts=daily.get('receipt_sha256s')
    if not receipts or not all(type(x)is str and len(x)==64 and set(x)<=set('0123456789abcdef')for x in receipts):raise ValueError('HIGHER_OBSTACLE_RECEIPTS')
    last=execution_frame.index[-1].tz_convert('UTC');delta=pd.Timedelta(days=1)if execution_period=='D1'else pd.Timedelta(hours=4)
    end=last+delta
    if end+pd.Timedelta(minutes=2)>excap:raise ValueError('HIGHER_OBSTACLE_EXECUTION_BAR_INCOMPLETE')
    desired=end.date()-timedelta(days=1)
    start=date.fromisoformat(daily['scope_start']);declared=date.fromisoformat(daily['scope_upper'])
    if not synthetic and start<POST_V2 or start>declared or declared>(cap-pd.Timedelta(minutes=2)).date()-timedelta(days=1):raise ValueError('HIGHER_OBSTACLE_DAILY_SCOPE')
    if any(t!=t.normalize() or t.date()<start or t.date()>declared for t in f.index.tz_convert('UTC')):raise ValueError('HIGHER_OBSTACLE_DAILY_LABEL')
    valid=set(f.index.tz_convert('UTC').date);invalid={date.fromisoformat(x)for x in daily['invalid_labels']}
    if len(invalid)!=len(daily['invalid_labels'])or invalid&valid or any(x<start or x>declared for x in invalid):raise ValueError('HIGHER_OBSTACLE_INVALID_LABELS')
    upper=min(desired,declared,(cap-pd.Timedelta(minutes=2)).date()-timedelta(days=1))
    periods=('W1','MN')if execution_period=='D1'else('D1','W1','MN')
    if not details:
        return {'status':'NOT_RUN_NO_CURRENT_CANDIDATES','M5':'LOCKED','periods':{},'counts':{},'higher_snapshots':0,'candidate_count':0,'formal':None,'score_authority':False,'global_first_obstacle':None},{}
    reports={};known=[];scans=0;hypotheses={};hypothesis_inputs={};refined={};dynamic_refined={};fib_refined={};dynamic_rows={}
    for p in periods:
        a,b=_period_bounds(p,desired);wanted=b if b<=desired else a-timedelta(days=1)
        groups=_groups(p,start,upper,valid,invalid);suffix=_suffix(groups,WINDOWS[p]);n=len(suffix)
        r={'period':p,'complete_groups':len(groups),'trailing_contiguous_groups':n,'required_warmup':FORMAL_MINIMUM[p],
           'expected_last_complete_group':wanted.isoformat(),'trailing_end':suffix[-1][1].isoformat()if suffix else None,
           'source_kind':'PROVIDER_NATIVE_D1'if p=='D1'else'DERIVED_COMPLETE_DAILY_GROUPS_NOT_PROVIDER_NATIVE',
           'status':'INSUFFICIENT_WARMUP_OR_EXPECTED_GROUP_UNPROVED','per_method':None,'known_valid_raw_horizontal':0,'formal':None}
        reports[p]=r
        if n<FORMAL_MINIMUM[p]or suffix[-1][1]!=wanted:continue
        x=_aggregate(f,suffix)
        if _frame_digest(x)[0][-1]!=_stamp(pd.Timestamp(wanted,tz='UTC')):raise ValueError('HIGHER_OBSTACLE_GROUP_ENDPOINT')
        root,oracle,audits,usable=_snapshot_exact(x,p,include_usable=True);scans+=1;raw,stats,_=root
        from .hybrid_higher_hypothetical_corridor import build_hypotheses
        try:hypotheses[p]=build_hypotheses(x,p,root,oracle)
        except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError):hypotheses[p]=None
        if hypotheses[p] is not None:hypothesis_inputs[p]=(x,root,oracle,audits,usable)

        counts={m:{'raw_count':stats[m]['detected'],'raw_geometry_complete':stats[m]['detector_oracle_full_multiset_equal'],
                    'known_valid_role_count':0,'terminal_role_count':0,'unproved_role_count':stats[m]['detected']}for m in METHODS}
        # Same current-role continuity as the approved higher-origin A path:
        # every elapsed *completed daily* observation after the last complete
        # group must exist. A close beyond the adverse role edge invalidates
        # current use, without granting a formal geometric exclusion.
        elapsed=pd.date_range(wanted+timedelta(days=1),desired,tz='UTC')
        continuity=bool(elapsed.isin(f.index).all()) and upper==desired
        after=f.loc[elapsed,'close'] if continuity else None
        r.update(elapsed_daily_closes=len(elapsed),elapsed_daily_role_continuity_proved=continuity,
                 adverse_close_role_not_current=0,unproved_continuity_role_count=0)
        identities=Counter((q['method'],str(q['zone'].zone_id),str(q['zone'].zone_version),tuple(_stamp(t)for t in q['zone'].anchor_dates))for q in raw)
        for q in raw:
            if q['method']!='horizontal':continue
            z=q['zone'];k=('horizontal',str(z.zone_id),str(z.zone_version),tuple(_stamp(t)for t in z.anchor_dates))
            if identities[k]!=1 or q['geometry']is not True or q['anchor']is not True:continue
            a=audits.get(z)
            if a is not None and a.state=='MATCH' and a.expected_status in ('INVALID','EXPIRED','FAILED_BREAK','CONVERSION_EXPIRED'):
                counts['horizontal']['terminal_role_count']+=1;counts['horizontal']['unproved_role_count']-=1;continue
            v,_=_role_row(q,a,oracle[2],x)
            if v is None:continue
            counts['horizontal']['known_valid_role_count']+=1;counts['horizontal']['unproved_role_count']-=1
            if z.zone_stars<3:continue
            if not continuity:
                r['unproved_continuity_role_count']+=1;continue
            role=v['role_kind'];lo,hi=float(z.zone_lower),float(z.zone_upper)
            if ((after<lo) if role=='support' else (after>hi)).any():
                r['adverse_close_role_not_current']+=1;continue
            known.append({'period':p,'method':'horizontal','role':v['role_kind'],'bounds':[float(z.zone_lower),float(z.zone_upper)],'identity':k});r['known_valid_raw_horizontal']+=1
        if v2_neutral_density is True:
            from .hybrid_neutral_density_obstacles import exact_neutral_density
            r['known_neutral_density_obstacles']=0
            if continuity and f.loc[elapsed,'is_closed'].eq(True).all() and stats['density']['detector_oracle_full_multiset_equal'] is True:
                group_sha=_frame_digest(x)[1]
                for q in raw:
                    if q['method']!='density':continue
                    z=q['zone'];k=('density',str(z.zone_id),str(z.zone_version),tuple(_stamp(t)for t in z.anchor_dates))
                    if identities[k]!=1:continue
                    witness=exact_neutral_density(x,q,oracle[2]['density'],k,group_sha)
                    if witness is None:continue
                    known.append({'period':p,'method':'density','role':'both','bounds':witness['bounds'],'identity':k,'role_scope':witness['role_scope'],'proof_id':witness['proof_id'],'source_group_frame_sha256':group_sha})
                    counts['density']['known_valid_role_count']+=1;counts['density']['unproved_role_count']-=1;r['known_neutral_density_obstacles']+=1
        r.update(status='CURRENT_CONDITIONAL_HORIZONTAL_AND_NEUTRAL_DENSITY_AUDITED_NOT_FULL_FUSION'if v2_neutral_density is True else'CURRENT_CONDITIONAL_HORIZONTAL_ROLE_AUDITED_NOT_FULL_FUSION',per_method=counts)
        # A completed-week dynamic boundary is not its current price. Reuse
        # the exact synthetic nested daily role proof and frozen weekly
        # projection clock; no live or H4 dynamic projection admission.
        if p=='W1' and execution_period=='D1' and synthetic:
            from .hybrid_higher_hypothetical_corridor import synthetic_weekly_dynamic_proofs
            from .hybrid_higher_dynamic_g12 import _project_time
            r.update(known_current_dynamic_roles=0,adverse_dynamic_roles=0,
                     dynamic_path_scope='SYNTHETIC_ONLY_CURRENT_PROJECTED_KNOWN_SUBSET')
            if not continuity or not f.loc[elapsed,'is_closed'].eq(True).all():continue
            roles=synthetic_weekly_dynamic_proofs(x,root,daily=f,synthetic=synthetic,instrument=instrument,source=source,captured_at=excap)
            if roles is None:continue
            dynamic_rows[p]=roles
            for role in roles:
                z=role['zone'];model=role['model']
                try:
                    project=lambda t:_project_time(model,complete_idx=len(x)-1,completed_end=role['completed_end'],at=t)
                    checks=[(float(f.loc[t,'close']),project(t+pd.Timedelta(days=1)))for t in elapsed]
                    point=project(end)
                except (ValueError,TypeError,KeyError,ArithmeticError):
                    continue
                if any(c<q if z.kind=='support' else c>q for c,q in checks):
                    r['adverse_dynamic_roles']+=1;continue
                known.append({'period':p,'method':role['method'],'role':z.kind,'bounds':[point,point],
                              'identity':role['key'],'projected_at':_stamp(end),
                              'nested_proof_sha256':digest(role['proof'])})
                r['known_current_dynamic_roles']+=1

    ATR=float(compute_indicators(execution_frame).atr20_prev.iloc[-1])
    details_out={};ct=Counter()
    for d in details:
        cid=d['candidate_id']
        if cid in details_out or d.get('instrument_id')!=instrument or d.get('execution_period')!=execution_period or _stamp(d['current_market_label'])!=_stamp(last)or (not synthetic and _stamp(d['actual_capture_at'])!=_stamp(excap)):raise ValueError('HIGHER_OBSTACLE_CANDIDATE_SCOPE')
        sid=digest([instrument,source,execution_period,execution_capture_at,execution_frame_sha])
        if d.get('snapshot_id')!=sid:raise ValueError('HIGHER_OBSTACLE_CANDIDATE_SNAPSHOT')
        entry=d.get('reference_current_close');direction=d.get('direction')
        out={'schema':'GDT_PRIVATE_CROSS_PERIOD_OBSTACLE_DIAGNOSTIC_V1','candidate_id':cid,'snapshot_id':sid,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
             'source_capture_at':None if synthetic else cap.isoformat(),'execution_capture_at':None if synthetic else excap.isoformat(),
             'market_clock_basis':'CURRENT_COMPLETE_EXECUTION_BAR_AND_FULLY_COMPLETED_NOMINAL_DAILY_GROUPS','historical_actual_known_at':None,
             'declared_daily_upper':declared.isoformat(),'evaluation_last_daily':desired.isoformat(),'source_daily_frame_sha256':daily['frame_sha256'],
             'source_receipts_sha256':digest(receipts),'per_period':reports,'nearest_known_higher_edge':None,'nearest_known_higher_distance':None,
             'nearest_known_higher_periods':[],'within_original_execution_4ATR':None,'local_model_space_ratio':None,
             'nearest_known_combined_edge':None,'nearest_known_combined_distance':None,'nearest_known_combined_periods':[],'combined_model_space_ratio':None,
             'unknown_nearer_possible':True,'global_first_obstacle':None,'effective_target':None,'reference_RR':None,'net_RR':None,'cost_status':'UNKNOWN','score_authority':False,'formal':None}
        if _pos(entry)and direction in ('long','short'):
            role='resistance'if direction=='long'else'support';poss=[]
            for q in known:
                if q['role']!=role and not (q.get('method')=='density' and q.get('role')=='both'):continue
                lo,hi=q['bounds']
                if hi<entry if direction=='long'else lo>entry:continue
                dist=max(0.,lo-entry if direction=='long'else entry-hi);poss.append((dist,lo if direction=='long'else hi,q['period']))
            if poss:
                dist=min(q[0]for q in poss);w=[q for q in poss if q[0]==dist]
                out['nearest_known_higher_periods']=sorted(set(q[2]for q in w));out['nearest_known_higher_distance']=dist
                # Coincident geometries across periods are one geometric edge,
                # not independently additive evidence. Zero/overlap unknown.
                if dist>0 and len(set(q[1]for q in w))==1:
                    out['nearest_known_higher_edge']=w[0][1];out['within_original_execution_4ATR']=dist<=4*ATR if _pos(ATR)else None
                    stop=d.get('conditional_model_protection')
                    if _pos(stop)and (stop<entry if direction=='long'else stop>entry):out['local_model_space_ratio']=dist/abs(entry-stop)
                    ct['KNOWN_HIGHER_GEOMETRIC_EDGE']+=1
                else:ct['OVERLAPPING_OR_TIED_HIGHER_GEOMETRY']+=1
            else:ct['NO_KNOWN_HIGHER_OPPOSING_GEOMETRY']+=1
        else:ct['CANDIDATE_PRICE_OR_DIRECTION_UNKNOWN']+=1
        # Current execution local and higher observations remain distinct.
        # A known overlap/tie in either scope cannot be skipped by choosing
        # the farther known geometry from another timeframe.
        local=d.get('seven_obstacle_diagnostic')or{}
        if local and (local.get('candidate_id')!=cid or local.get('snapshot_id')!=sid):raise ValueError('HIGHER_OBSTACLE_LOCAL_CANDIDATE_BINDING')
        if local.get('reason')=='KNOWN_LOCAL_GEOMETRY_OVERLAPPING_OR_TIED'or out['nearest_known_higher_distance']==0:
            out['combined_known_status']='OVERLAPPING_OR_TIED_LOCAL_OR_HIGHER'
        else:
            choices=[]
            if _pos(local.get('known_local_nearest_edge'))and _pos(local.get('known_local_distance')):
                choices.append((local['known_local_distance'],local['known_local_nearest_edge'],[execution_period]))
            if _pos(out['nearest_known_higher_edge'])and _pos(out['nearest_known_higher_distance']):
                choices.append((out['nearest_known_higher_distance'],out['nearest_known_higher_edge'],out['nearest_known_higher_periods']))
            if choices:
                md=min(x[0]for x in choices);near=[x for x in choices if x[0]==md]
                if len(set(x[1]for x in near))==1:
                    out.update(nearest_known_combined_edge=near[0][1],nearest_known_combined_distance=md,
                               nearest_known_combined_periods=sorted({p for x in near for p in x[2]}),combined_known_status='KNOWN_RAW_GEOMETRY_ONLY_NOT_GLOBAL_FIRST_OBSTACLE')
                    stop=d.get('conditional_model_protection')
                    if _pos(entry)and _pos(stop)and(stop<entry if direction=='long'else stop>entry):out['combined_model_space_ratio']=md/abs(entry-stop)
                else:out['combined_known_status']='TIED_LOCAL_AND_HIGHER_GEOMETRY_UNKNOWN'
            else:out['combined_known_status']='NO_KNOWN_LOCAL_OR_HIGHER_GEOMETRY'
        out['known_combined_layout_paths']=_path_references(d,known,out,execution_frame_sha)
        if out['known_combined_layout_paths']:
            for path in out['known_combined_layout_paths']['paths']:
                ct['COMBINED_LAYOUT_'+path['status']]+=1
        from .hybrid_higher_hypothetical_corridor import audit as audit_hypotheses
        out['known_higher_d02_path_envelopes']=[]
        for path in (out.get('known_combined_layout_paths')or{}).get('paths',[]):
            e=path.get('nearest_known_edge')
            for p in path.get('nearest_known_periods',[]):
                if hypotheses.get(p) is None or e is None or (p=='W1' and path.get('nearest_projected_role_receipts')):continue
                a=audit_hypotheses(path['reference_entry'],direction,e,hypotheses[p])
                if a is None:continue
                row={'path':path['path'],'reference_sha256':out['known_combined_layout_paths']['reference_sha256'],'receipt':a}
                if p not in refined:
                    from .hybrid_higher_hypothetical_corridor import refine_horizontal
                    fx,fr,fo,fa,fu=hypothesis_inputs[p]
                    try:refined[p]=refine_horizontal(fx,p,fr,fo,fa,hypotheses[p],members=fu)
                    except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError):refined[p]=None
                narrow=refined[p]
                if narrow is not None:
                    na=audit_hypotheses(path['reference_entry'],direction,e,narrow)
                    if na is not None:
                        proof={k:narrow[k] for k in ('role_binding_scope','horizontal_cutoff_excluded','horizontal_role_proved',
                          'conditional_cutoff_exclusion_sha256','conditional_role_binding_sha256','conditional_graph_role_slots',
                          'original_graph_role_slots','formal_exclusions_added')}
                        proof.update(original_receipt_sha256=a['receipt_sha256'],reference_sha256=row['reference_sha256'],
                                     conditional_receipt=na)
                        proof['proof_sha256']=digest(proof)
                        row['conditional_horizontal_role_narrowing']=proof
                        if p=='W1' and synthetic:
                            if p not in dynamic_refined:
                                from .hybrid_higher_hypothetical_corridor import refine_synthetic_weekly_dynamic
                                fx,fr,fo,fa,fu=hypothesis_inputs[p]
                                try:dynamic_refined[p]=refine_synthetic_weekly_dynamic(fx,fr,narrow,daily=f,synthetic=synthetic,instrument=instrument,source=source,captured_at=excap,exact_rows=dynamic_rows.get(p))
                                except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError,IndexError):dynamic_refined[p]=None
                            dn=dynamic_refined[p]
                            if dn is not None:
                                da=audit_hypotheses(path['reference_entry'],direction,e,dn)
                                if da is not None:
                                    dp={k:dn[k] for k in ('dynamic_nested_role_counts','nested_role_binding_sha256','prior_role_slots','new_role_slots','dynamic_scope','formal_exclusions_added')}
                                    dp.update(prior_receipt_sha256=na['receipt_sha256'],reference_sha256=row['reference_sha256'],conditional_receipt=da)
                                    dp['proof_sha256']=digest(dp)
                                    row['conditional_synthetic_weekly_dynamic_narrowing']=dp
                                    # The nominal cutoff role graph remains hypothetical;
                                    # do not attach its unprojected price as a current reference.
                                    row['conditional_dynamic_reference']=None
                                    if p not in fib_refined:
                                        from .hybrid_higher_hypothetical_corridor import refine_fib_detector_cutoff
                                        fx,fr,fo,fa,fu=hypothesis_inputs[p]
                                        try:fib_refined[p]=refine_fib_detector_cutoff(fx,p,fr,fo,fa,dn,members=fu)
                                        except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError,IndexError):fib_refined[p]=None
                                    fn=fib_refined[p]
                                    if fn is not None:
                                        fra=audit_hypotheses(path['reference_entry'],direction,e,fn)
                                        if fra is not None:
                                            fp={k:fn[k] for k in ('cutoff_fib_context_count','nearby_parent_status_counts','cutoff_fib_context_sha256',
                                               'cutoff_fib_prior_role_slots','cutoff_fib_new_role_slots','frozen_terminal_context_eligibility','formal_exclusions_added','fib_scope')}
                                            fp.update(prior_receipt_sha256=da['receipt_sha256'],conditional_receipt=fra)
                                            fp['proof_sha256']=digest(fp)
                                            row['conditional_synthetic_fib_detector_cutoff']=fp


                out['known_higher_d02_path_envelopes'].append(row)
        details_out[cid]=out
    summary={'status':'PRIVATE_CURRENT_CROSS_PERIOD_KNOWN_GEOMETRY_ONLY','M5':'LOCKED','periods':reports,'counts':dict(ct),'higher_snapshots':scans,
            'candidate_count':len(details),'derived_not_native':['W1','MN'],'formal':None,'score_authority':False,'global_first_obstacle':None}
    if retain_inventory:
        receipt={'schema':'GDT_PRIVATE_HIGHER_PATH_INVENTORY_V1','M5':'LOCKED',
                 'publication':'BLOCKED_PRIVATE_ONLY','score_authority':False,
                 'raw_geometry_universe_complete':False,'execution_period':execution_period,
                 'execution_frame_sha256':execution_frame_sha,'source_daily_frame_sha256':daily['frame_sha256'],
                 'source_receipts_sha256':digest(receipts),'evaluation_last_daily':desired.isoformat(),
                 'current_execution_end':_stamp(end),'synthetic':synthetic,'known':known}
        receipt['inventory_sha256']=digest(receipt)
        summary['private_path_inventory_receipt']=receipt
    return summary,details_out


def verify_owner_higher_reference(detail,receipt,execution_frame_sha,*,synthetic):
    """Replay current selected path arithmetic from retained same-owner subset."""
    out=detail.get('higher_obstacle_diagnostic')
    if not isinstance(out,dict) or not isinstance(receipt,dict):return False
    if (receipt.get('schema')!='GDT_PRIVATE_HIGHER_PATH_INVENTORY_V1'
        or receipt.get('inventory_sha256')!=digest({k:v for k,v in receipt.items() if k!='inventory_sha256'})
        or receipt.get('M5')!='LOCKED' or receipt.get('publication')!='BLOCKED_PRIVATE_ONLY'
        or receipt.get('score_authority') is not False or receipt.get('raw_geometry_universe_complete') is not False
        or receipt.get('synthetic') is not synthetic or receipt.get('execution_period')!=detail.get('execution_period')
        or receipt.get('execution_frame_sha256')!=execution_frame_sha
        or any(receipt.get(k)!=out.get(k) for k in ('source_daily_frame_sha256','source_receipts_sha256','evaluation_last_daily'))
        or out.get('candidate_id')!=detail.get('candidate_id') or out.get('snapshot_id')!=detail.get('snapshot_id')):
        return False
    period=detail['execution_period']
    end=pd.Timestamp(_stamp(detail['current_market_label']))+(pd.Timedelta(days=1) if period=='D1' else pd.Timedelta(hours=4))
    if receipt.get('current_execution_end')!=_stamp(end):return False
    known=receipt.get('known')
    if not isinstance(known,list):return False
    for row in known:
        if row.get('method')=='density':
            from .hybrid_neutral_density_obstacles import NEUTRAL_SCOPE
            if not(row.get('role')=='both' and row.get('period')in ('D1','W1','MN') and row.get('role_scope')==NEUTRAL_SCOPE and all(isinstance(row.get(k),str)and len(row[k])==64 and set(row[k])<=set('0123456789abcdef')for k in ('proof_id','source_group_frame_sha256')) and len(row.get('bounds',()))==2 and all(_pos(v)for v in row['bounds']) and row['bounds'][0]<row['bounds'][1]):return False
        if row.get('method') in ('trendline','channel') and not (
            synthetic is True and period=='D1' and row.get('period')=='W1'
            and row.get('projected_at')==receipt['current_execution_end']
            and type(row.get('nested_proof_sha256')) is str and len(row['nested_proof_sha256'])==64
            and set(row['nested_proof_sha256'])<=set('0123456789abcdef')
            and len(row['bounds'])==2 and row['bounds'][0]==row['bounds'][1]):
            return False
    return _path_references(detail,known,out,execution_frame_sha)==out.get('known_combined_layout_paths')

def g_cross_period_entry_comparison(detail):
    """Recheck arithmetic and precedence of bound local and combined G paths.

    The higher inventory has already been replayed by owner handoff. This
    report-only check rejects inconsistencies; it cannot establish new roles,
    global obstacle completeness, score authority or actual prices/fills.
    """
    from .hybrid_conditional_plan import build
    from .hybrid_known_seven_path_reference import g_stage_entry_edge_comparison,_stage_basis,_missing_nearer_close_edge
    from src.production.costs import gross_rr
    local=g_stage_entry_edge_comparison(detail)
    if not local:return []
    try:
        d=detail['higher_obstacle_diagnostic'];h=d['known_combined_layout_paths']
        ref=detail['known_seven_path_reference'];p=build(detail);q,stop,paths=_stage_basis(detail,p)
        if (h.get('schema')!='GDT_PRIVATE_CROSS_PERIOD_KNOWN_LAYOUT_PATHS_V1'
            or h.get('reference_sha256')!=digest({k:v for k,v in h.items()if k!='reference_sha256'})
            or h.get('candidate_id')!=detail['candidate_id'] or h.get('snapshot_id')!=detail['snapshot_id']
            or h.get('local_reference_sha256')!=ref['reference_sha256']
            or h.get('execution_frame_sha256')!=ref['source_frame_sha256'] or h.get('plan_sha256')!=p['plan_sha256']
            or h.get('M5')!='LOCKED' or h.get('publication')!='BLOCKED_PRIVATE_ONLY'
            or h.get('score_authority') is not False or h.get('unknown_nearer_possible') is not True
            or any(k not in h or h[k] is not None for k in ('global_first_obstacle','effective_target','net_RR','actual_fill','formal'))
            or d.get('candidate_id')!=h['candidate_id'] or d.get('snapshot_id')!=h['snapshot_id']
            or any(h.get(k)!=d.get(v) or h.get(k) is None for k,v in (
                ('daily_frame_sha256','source_daily_frame_sha256'),('daily_receipts_sha256','source_receipts_sha256'),
                ('evaluation_last_daily','evaluation_last_daily')))
            or len(h['paths'])!=len(paths)):return []
        side=detail['direction'];sign=1 if side=='long'else -1
        result=[]
        for a,b,j in zip(local,h['paths'],paths,strict=True):
            entry=a['reference_entry'];near=b['nearest_known_edge'];target=b['known_subset_buffered_target'];rr=b['gross_scenario_RR']
            le=a['entry_known_subset_edge'];ls=a['entry_subset_status'];bs=b['status']
            if (b['path']!=a['path'] or a['path']!=j['path'] or b['reference_entry']!=entry
                or b['reference_stop']!=stop or b['risk_distance']!=abs(entry-stop)
                or b.get('stop_basis')!=a['stop_basis']):return []
            if ls=='KNOWN_ROLE_OVERLAP_OR_TIE_NO_SCENARIO' and bs!='LOCAL_OVERLAP_OR_TIE_REMAINS_UNKNOWN':return []
            if bs=='LOCAL_CLOSE_EDGE_DISCREPANCY_REMAINS_UNKNOWN' and ls!='CLOSE_BOUND_NEARER_EDGE_MISSING_NO_SCENARIO':return []
            if ls=='CLOSE_BOUND_NEARER_EDGE_MISSING_NO_SCENARIO':
                if bs=='NO_KNOWN_COMBINED_EDGE_WITHIN_STAGE_4ATR':return []
                if bs in ('CONDITIONAL_COMBINED_KNOWN_SUBSET_IF_RETAINED','NEAREST_EDGE_NO_POSITIVE_BUFFERED_REWARD') and (
                    not _pos(near) or _missing_nearer_close_edge(p,entry,sign,q['atr_prior'],
                        sign*(near-entry),current_close=detail.get('reference_current_close'),recovery=True)):return []
            if bs in ('CONDITIONAL_COMBINED_KNOWN_SUBSET_IF_RETAINED','NEAREST_EDGE_NO_POSITIVE_BUFFERED_REWARD'):
                if not _pos(near) or not 0<sign*(near-entry)<=4*q['atr_prior'] or (le is not None and sign*(near-le)>0):return []
                periods=b['nearest_known_periods'];methods=b['nearest_known_methods']
                if not periods or not methods or not set(periods)<={'D1','H4','W1','MN'} or not set(methods)<={'horizontal','trendline','channel','density'}:return []
                calc=gross_rr(entry,stop,near-sign*q['target_buffer'],side)
                if bs=='CONDITIONAL_COMBINED_KNOWN_SUBSET_IF_RETAINED':
                    if rr!=calc or rr is None or target!=near-sign*q['target_buffer']:return []
                elif calc is not None or target is not None or rr is not None:return []
                if (set(methods)&{'trendline','channel'} or j.get('future_projection_must_be_rechecked')) and b.get('future_projection_must_be_rechecked') is not True:return []
                relation=('CROSS_PERIOD_EDGE_ADDS_KNOWN_REFERENCE' if le is None else
                    'CROSS_PERIOD_NEARER_EDGE_SUPERSEDES_LOCAL' if sign*(near-le)<0 else 'COMBINED_RETAINS_LOCAL_EDGE')
            elif bs in ('LOCAL_OVERLAP_OR_TIE_REMAINS_UNKNOWN','KNOWN_COMBINED_OVERLAP_OR_TIE_NO_SCENARIO','NO_KNOWN_COMBINED_EDGE_WITHIN_STAGE_4ATR','LOCAL_CLOSE_EDGE_DISCREPANCY_REMAINS_UNKNOWN'):
                if any(x is not None for x in (near,target,rr)):return []
                if bs=='NO_KNOWN_COMBINED_EDGE_WITHIN_STAGE_4ATR' and le is not None:return []
                relation=('LOCAL_CLOSE_EDGE_DISCREPANCY_REMAINS_UNKNOWN' if bs=='LOCAL_CLOSE_EDGE_DISCREPANCY_REMAINS_UNKNOWN'
                          else 'COMBINED_OVERLAP_OR_TIE_NO_SCENARIO' if bs!='NO_KNOWN_COMBINED_EDGE_WITHIN_STAGE_4ATR' else 'COMBINED_KNOWN_EDGE_UNKNOWN')
            else:return []
            result.append({**a,'combined_precedence':relation,'combined_subset_status':bs,
                'combined_known_subset_edge':near,'combined_known_subset_buffered_target':target,
                'combined_known_subset_gross_RR':rr,'combined_known_periods':b['nearest_known_periods'],
                'dynamic_recheck_required':bool(a['dynamic_recheck_required'] or b.get('future_projection_must_be_rechecked'))})
        return result
    except (KeyError,ValueError,TypeError,AttributeError,IndexError,ArithmeticError):return []
