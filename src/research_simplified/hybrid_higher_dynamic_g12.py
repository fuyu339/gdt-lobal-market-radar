"""Synthetic owner-bound weekly dynamic A and daily current approach B.

Completed W1 source role proof is independently checked against nested D1.
Extrapolate the fixed recognition model to each completed D1 close using the
same seven-day nominal UTC clock. No future model fitting or score authority.
"""
from collections import Counter
from datetime import date,timedelta
from math import isfinite
import pandas as pd
from src.indicators import compute_indicators
from .hybrid_current_kernel import _frame_digest
from .hybrid_higher_context import WINDOWS,FORMAL_MINIMUM,_groups,_suffix,_aggregate,_period_bounds
from .hybrid_math import _stamp,digest,_snapshot_exact,proximity
from .hybrid_higher_hypothetical_corridor import synthetic_weekly_dynamic_proofs
from .hybrid_g12_prospective import prospective_layout


def _project_time(model,*,complete_idx,completed_end,at):
    elapsed=pd.Timestamp(at)-pd.Timestamp(completed_end)
    if not pd.Timedelta(0)<=elapsed<pd.Timedelta(days=7):raise ValueError('W1_DYNAMIC_ELAPSED_TIME')
    k=complete_idx+elapsed/pd.Timedelta(days=7)
    if k<model['recognition_idx']:raise ValueError('W1_DYNAMIC_BEFORE_RECOGNITION')
    v=model['base_price']+model['slope']*(k-model['base_idx'])+model['offset']
    if not isfinite(v) or v<=0:raise ValueError('W1_DYNAMIC_INVALID_POINT')
    return float(v)


def evaluate(daily,*,asset,instrument,source,execution_frame,execution_frame_sha,
             execution_capture_at,analysis_at,synthetic,tick_size=None,tick_basis=None):
    if synthetic is not True or not instrument.startswith('SYNTHETIC_') or source!='SYNTHETIC_FIXTURE':
        return {'status':'NOT_RUN_REAL_NESTED_DYNAMIC_ROLE_ADMISSION_UNPROVED','M5':'LOCKED'},[]
    f=daily['frame'];cap=pd.Timestamp(_stamp(daily['captured_at']))
    if daily.get('asset')!=asset or daily.get('period')!='D1' or cap!=pd.Timestamp(_stamp(execution_capture_at)) or cap>pd.Timestamp(_stamp(analysis_at)):
        raise ValueError('W1_DYNAMIC_OWNER_SCOPE')
    if (_frame_digest(f)[1]!=daily['frame_sha256'] or _frame_digest(execution_frame)[1]!=execution_frame_sha
        or _frame_digest(f.loc[execution_frame.index])[1]!=execution_frame_sha):
        raise ValueError('W1_DYNAMIC_OWNER_PARITY')
    last=execution_frame.index[-1];desired=last.date()
    if len(execution_frame)!=250 or not execution_frame.index.equals(pd.date_range(end=last,periods=250,freq='D',tz='UTC')):
        raise ValueError('W1_DYNAMIC_D1_PREFIX')
    start=date.fromisoformat(daily['scope_start']);upper=date.fromisoformat(daily['scope_upper'])
    valid=set(f.index.tz_convert('UTC').date);invalid={date.fromisoformat(i)for i in daily['invalid_labels']}
    receipts=daily.get('receipt_sha256s')
    if (not receipts or not all(type(x)is str and len(x)==64 and set(x)<=set('0123456789abcdef')for x in receipts)
        or not start<=desired<=upper or upper>(cap-pd.Timedelta(minutes=2)).date()-timedelta(days=1)
        or desired!=max(valid) or valid&invalid or len(invalid)!=len(daily['invalid_labels'])
        or any(t!=t.normalize() or not start<=t.date()<=upper for t in f.index)
        or any(not start<=i<=upper for i in invalid)):
        raise ValueError('W1_DYNAMIC_OWNER_CLOCK_RECEIPT')
    a,b=_period_bounds('W1',desired);wanted=b if b<=desired else a-timedelta(days=1)
    suffix=_suffix(_groups('W1',start,desired,valid,invalid),WINDOWS['W1'])
    summary={'status':'INSUFFICIENT_WARMUP_OR_EXPECTED_GROUP_UNPROVED','trailing_groups':len(suffix),'counts':{},'M5':'LOCKED','score_authority':False}
    if len(suffix)<FORMAL_MINIMUM['W1'] or suffix[-1][1]!=wanted:return summary,[]
    elapsed=pd.date_range(wanted+timedelta(days=1),desired,tz='UTC')
    if not elapsed.isin(f.index).all():return {**summary,'status':'ELAPSED_D1_CONTINUITY_UNPROVED'},[]
    x=_aggregate(f,suffix);root,(_,points,_),_=_snapshot_exact(x,'W1')
    # Completed W1 only: the daily approach projection must not be used
    # as the contemporaneous weekly close/ATR or weekly reaction context.
    from .hybrid_nested_current_attention import completed_context
    from .hybrid_math import _tr_atr
    from src.production.structure.reviewer import oracle
    rebuilt=_aggregate(f,suffix);rebuilt.index+=pd.Timedelta(days=1)
    _,derived_points=oracle(rebuilt,'W1',include_points=True)
    weekly_context=completed_context(x,points,_tr_atr(x)[-1][-1],
        rebuilt,derived_points,_tr_atr(rebuilt)[-1][-1])
    roles=synthetic_weekly_dynamic_proofs(x,root,daily=f,synthetic=True,instrument=instrument,source=source,captured_at=execution_capture_at)
    if roles is None:return {**summary,'status':'NESTED_W1_ROLE_PROOF_UNPROVED'},[]
    count=Counter();rows=[];bar=execution_frame.iloc[-1];ind=compute_indicators(execution_frame)
    atr=float(ind.atr20.iloc[-1]);previous=float(ind.atr20_prev.iloc[-1]);sid=digest([instrument,source,'D1',execution_capture_at,execution_frame_sha])
    for r in roles:
        z=r['zone'];model=r['model'];role=z.kind;side='long'if role=='support'else'short';strategy='G1'if side=='long'else'G2'
        count[r['method']+'|PROVED_COMPLETED_W1_ROLE']+=1
        p=lambda t:_project_time(model,complete_idx=len(x)-1,completed_end=r['completed_end'],at=t)
        closes=[{'label':_stamp(t),'projection':p(t+pd.Timedelta(days=1)),'close':float(f.loc[t,'close'])}for t in elapsed]
        if any(c['close']<c['projection'] if side=='long' else c['close']>c['projection'] for c in closes):
            count[r['method']+'|ELAPSED_D1_ADVERSE_CLOSE']+=1;continue
        point=p(last+pd.Timedelta(days=1));pr=proximity(lower=point,upper=point,role=role,price=float(bar.close),low=float(bar.low),high=float(bar.high),atr=atr)
        count[strategy+'|'+pr['status']]+=1
        if not pr['approach']:continue
        # Projection price is NOT structure identity. Recognition hash, anchors
        # and original model stay fixed while daily projection advances.
        ident=('W1',str(z.zone_id),str(z.zone_version),role,tuple(_stamp(t)for t in z.anchor_dates),r['method'],model['recognition_sha256'])
        layout=prospective_layout(instrument=instrument,period='D1',direction=side,lower=point,upper=point,current_close=float(bar.close),atr_prior=previous,tick_size=tick_size,tick_basis=tick_basis)
        row=dict(schema='GDT_W1_DYNAMIC_G12_CONDITIONAL_V1',strategy=strategy,direction=side,origin_period='W1',observation_period='D1',
            snapshot_id=sid,candidate_id=digest([sid,strategy,ident,side]),structure_id=digest([instrument,source,'W1',ident]),
            evidence_A={'identity':ident,'kind':role,'period':'W1','method':r['method'],'bounds':[point,point],
                'model':model,'nested_proof':r['proof'],'recognition_end':r['recognition_end'],'completed_end':r['completed_end'],'complete_idx':len(x)-1,
                'last_complete_group':wanted.isoformat(),'projection_at':_stamp(last+pd.Timedelta(days=1)),
                'elapsed_close_checks':closes,'higher_frame_sha256':r['proof']['nominal_higher_sha256']},
            evidence_B=pr,reference_layout=layout,phase='APPROACH_OBSERVED',execution_frame_sha256=execution_frame_sha,
            source_daily_frame_sha256=daily['frame_sha256'],source_receipts_sha256=digest(receipts),market_label=_stamp(last),
            M5='LOCKED',publication='BLOCKED_PRIVATE_ONLY',synthetic=True,score_authority=False,stage_score=None,
            global_first_obstacle=None,effective_target=None,reference_RR=None,formal=None,actual_fill=None)
        a=row['evidence_A']
        a['exact_role_evidence']={'role':role,'higher_frame_sha256':a['higher_frame_sha256'],
            'nested_proof':a['nested_proof'],'recognition_end':a['recognition_end'],'model':a['model'],
            'complete_idx':a['complete_idx'],'completed_end':a['completed_end']}
        # Completed W1 origin-member quality only; no D1 freshness, fused T,
        # historical reaction score increment, actual Attention or formal grant.
        reactions=r['same_role_reactions']
        if reactions:
            try:
                from .hybrid_math import _T_quality_scalars,_interval
                ids=[i for i,v in reactions];mx=max(float(v)for i,v in reactions)
                if len(ids)==len(set(ids)) and set(ids)<=set(r['proof']['nested_reaction_ids']):
                    scalars=_T_quality_scalars(len(ids),mx,0,(r['method'],))
                    atoms={k:scalars[k] if k in ('test_count','reaction','methods') else None for k in ('test_count','zone_age','reaction','freshness','methods')}
                    quality=dict(schema='GDT_W1_G12_RAW_MEMBER_T_PARTIAL_V1',candidate_id=row['candidate_id'],
                        snapshot_id=sid,origin_period='W1',completed_end=a['completed_end'],method=r['method'],role=role,
                        nested_proof_sha256=digest(r['proof']),same_role_reaction_ids=ids,independent_reaction_count=len(ids),
                        max_reaction_ATR_multiple=mx,T_atoms=atoms,T_interval=_interval(list(atoms.values()),[.2]*5),
                        fused_T=None,Attention=None,score_authority=False,independent_incremental_atom_proved=False,
                        scope='SYNTHETIC_COMPLETED_W1_RAW_MEMBER_ONLY',M5='LOCKED',publication='BLOCKED_PRIVATE_ONLY')
                    quality['quality_sha256']=digest(quality);row['raw_member_T_partial']=quality
            except (ValueError,TypeError,KeyError,ArithmeticError):pass
        if weekly_context is not None and row.get('raw_member_T_partial') is not None:
            close,wa,rpart=weekly_context
            completed_point=p(pd.Timestamp(r['completed_end']))
            from .hybrid_math import _c,_interval
            atoms={'C':_c(abs(completed_point-close),wa),**rpart}
            rr=_interval([atoms[k] for k in ('R_structure','R_slope','R_retracement')],[.4,.3,.3])
            row['completed_weekly_CR']={
                'schema':'GDT_W1_G12_COMPLETED_ORIGIN_CR_V1','candidate_id':row['candidate_id'],
                'nested_proof_sha256':digest(a['nested_proof']),'completed_end':a['completed_end'],
                'completed_close':close,'completed_atr':wa,'completed_projection':completed_point,
                'atoms':atoms,'R_interval':rr,
                'conditional_member_S_interval':_interval([atoms['C'],quality['T_interval'],rr],[.4,.3,.3]),
                'completed_clock_parity':True,'fused_T':None,'Attention':None,'score_authority':False}
        row['receipt_sha256']=digest(row);rows.append(row)
    if len({r['candidate_id']for r in rows})!=len(rows):raise ValueError('W1_DYNAMIC_DUPLICATE')
    return {**summary,'status':'CURRENT_W1_DYNAMIC_CONDITIONAL_A_B','counts':dict(count),'conditional_candidate_count':len(rows)},rows


def verify_current_projection(e,execution_frame):
    """Recompute actual elapsed daily prices and all projection clocks.
    Producer-only nested proof: no external JSON may invoke owner scoring.
    """
    from .hybrid_math import _stamp
    try:
        a=e['evidence_A'];m=a['model'];p=a['nested_proof'];ident=a['identity']
        if not (e['schema']=='GDT_W1_DYNAMIC_G12_CONDITIONAL_V1' and e['synthetic'] is True
            and a['method'] in ('trendline','channel') and len(ident)==7 and ident[5]==a['method']
            and ident[6]==m['recognition_sha256'] and m['source_timeframe']=='W1'
            and p['model_sha256']==digest(m) and p['nominal_higher_sha256']==a['higher_frame_sha256']
            and p['nested_reaction_ids'] and len(set(p['nested_reaction_ids']))==len(p['nested_reaction_ids'])
            and a['recognition_end']==m['recognition_at']
            and type(a['complete_idx'])is int and a['complete_idx']>=m['recognition_idx']):return False
        end=pd.Timestamp(a['completed_end']);last=execution_frame.index[-1]
        if a['projection_at']!=_stamp(last+pd.Timedelta(days=1)):return False
        x=pd.date_range(end,last,tz='UTC') if end<=last else pd.DatetimeIndex([],tz='UTC')
        if not x.isin(execution_frame.index).all():return False
        def project(t):return _project_time(m,complete_idx=a['complete_idx'],completed_end=end,at=t)
        checks=[{'label':_stamp(t),'projection':project(t+pd.Timedelta(days=1)),'close':float(execution_frame.loc[t,'close'])}for t in x]
        if checks!=a['elapsed_close_checks'] or any(v['close']<v['projection'] if e['direction']=='long'else v['close']>v['projection'] for v in checks):return False
        return a['bounds']==[project(last+pd.Timedelta(days=1))]*2 and a['exact_role_evidence']=={'role':a['kind'],'higher_frame_sha256':a['higher_frame_sha256'],'nested_proof':p,'recognition_end':a['recognition_end'],'model':m,'complete_idx':a['complete_idx'],'completed_end':a['completed_end']}
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,IndexError):return False


def verify_raw_member_T(e):
    """Receipt-bound diagnostic arithmetic; no scoring or new source authority."""
    from .hybrid_math import _T_quality_scalars,_interval
    q=e.get('raw_member_T_partial')
    if not isinstance(q,dict):return None
    try:
        a=e['evidence_A'];ids=q['same_role_reaction_ids']
        if not (e['schema']=='GDT_W1_DYNAMIC_G12_CONDITIONAL_V1' and e['synthetic'] is True
                and e['receipt_sha256']==digest({k:v for k,v in e.items()if k!='receipt_sha256'})
                and q['quality_sha256']==digest({k:v for k,v in q.items()if k!='quality_sha256'})
                and q['schema']=='GDT_W1_G12_RAW_MEMBER_T_PARTIAL_V1'
                and q['scope']=='SYNTHETIC_COMPLETED_W1_RAW_MEMBER_ONLY' and q['M5']=='LOCKED'
                and q['publication']=='BLOCKED_PRIVATE_ONLY' and q['origin_period']==a['period']=='W1'
                and q['candidate_id']==e['candidate_id'] and q['snapshot_id']==e['snapshot_id']
                and q['method']==a['method'] in ('trendline','channel') and q['role']==a['kind']
                and q['completed_end']==a['completed_end'] and q['nested_proof_sha256']==digest(a['nested_proof'])
                and isinstance(ids,list) and len(set(ids))==len(ids)==q['independent_reaction_count']
                and set(ids)<=set(a['nested_proof']['nested_reaction_ids'])
                and q['fused_T'] is None and q['Attention'] is None and q['score_authority'] is False
                and q['independent_incremental_atom_proved'] is False):
            return None
        s=_T_quality_scalars(q['independent_reaction_count'],q['max_reaction_ATR_multiple'],0,(q['method'],))
        atoms={k:s[k] if k in ('test_count','reaction','methods') else None for k in ('test_count','zone_age','reaction','freshness','methods')}
        t=_interval(list(atoms.values()),[.2]*5)
        if atoms!=q['T_atoms'] or t!=q['T_interval']:return None
        return {'scope':q['scope'],'T_atoms':atoms,'T_interval':t,'fused_T':None,'Attention':None,'score_authority':False}
    except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError):return None


def verify_completed_weekly_CR(e):
    """Receipt-bound completed origin diagnostics only, never D1 score."""
    from .hybrid_math import _c,_interval
    try:
        member=verify_raw_member_T(e)
        if member is None:return None
        q=e['completed_weekly_CR'];a=e['evidence_A'];atoms=q['atoms']
        if (q['schema']!='GDT_W1_G12_COMPLETED_ORIGIN_CR_V1'
            or q['candidate_id']!=e['candidate_id']
            or q['nested_proof_sha256']!=digest(a['nested_proof'])
            or q['completed_end']!=a['completed_end']
            or q['completed_clock_parity'] is not True
            or q['fused_T'] is not None or q['Attention'] is not None or q['score_authority'] is not False
            or set(atoms)!={'C','R_structure','R_slope','R_retracement'}):return None
        point=_project_time(a['model'],complete_idx=a['complete_idx'],completed_end=a['completed_end'],at=a['completed_end'])
        close=q['completed_close'];atr=q['completed_atr']
        if (q['completed_projection']!=point or not all(isfinite(v) and v>0 for v in (close,atr))
            or atoms['C']!=_c(abs(point-close),atr)
            or atoms['R_structure'] not in (None,0,25,50,75,100)
            or atoms['R_slope'] not in (None,15,30,50,70,85,100)
            or atoms['R_retracement'] is not None):return None
        rr=_interval([atoms[k] for k in ('R_structure','R_slope','R_retracement')],[.4,.3,.3])
        ss=_interval([atoms['C'],member['T_interval'],rr],[.4,.3,.3])
        if q['R_interval']!=rr or q['conditional_member_S_interval']!=ss:return None
        return {'scope':'COMPLETED_W1_ORIGIN_NOT_D1_APPROACH','atoms':atoms,
            'R_interval':rr,'conditional_raw_member_S_interval':ss,
            'fused_T':None,'Attention':None,'score_authority':False}
    except (KeyError,TypeError,ValueError,AttributeError,ArithmeticError):return None
