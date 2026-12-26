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

def evaluate(daily,*,asset,instrument,source,execution_period,execution_frame,execution_frame_sha,
             execution_capture_at,analysis_at,details,synthetic):
    if synthetic is not True or not (str(instrument).startswith("SYNTHETIC_") and str(source).startswith("SYNTHETIC_")):
        raise ValueError("PUBLIC_HIGHER_OBSTACLE_SYNTHETIC_ONLY")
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
    reports={};known=[];scans=0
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
        root,oracle,audits=_snapshot_exact(x,p);scans+=1;raw,stats,_=root
        counts={m:{'raw_count':stats[m]['detected'],'raw_geometry_complete':stats[m]['detector_oracle_full_multiset_equal'],
                    'known_valid_role_count':0,'terminal_role_count':0,'unproved_role_count':stats[m]['detected']}for m in METHODS}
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
            known.append({'period':p,'method':'horizontal','role':v['role_kind'],'bounds':[float(z.zone_lower),float(z.zone_upper)],'identity':k});r['known_valid_raw_horizontal']+=1
        r.update(status='CURRENT_CONDITIONAL_HORIZONTAL_ROLE_AUDITED_NOT_FULL_FUSION',per_method=counts)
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
                if q['role']!=role:continue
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
        details_out[cid]=out
    return {'status':'PRIVATE_CURRENT_CROSS_PERIOD_KNOWN_GEOMETRY_ONLY','M5':'LOCKED','periods':reports,'counts':dict(ct),'higher_snapshots':scans,
            'candidate_count':len(details),'derived_not_native':['W1','MN'],'formal':None,'score_authority':False,'global_first_obstacle':None},details_out
