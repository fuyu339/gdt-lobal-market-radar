"""Current D1 G1/G2 approach with independently audited W1/MN horizontal A.

Derive complete nominal groups from the caller's admitted D1 source, once per
period. All elapsed D1 closes after the last completed group must be present
and must respect the protective side. A/B is candidate-only evidence; no
rating, score, fill, global obstacle or formal authority is transferred.
"""
from collections import Counter
from datetime import date,timedelta
import pandas as pd
from src.indicators import compute_indicators
from .hybrid_current_kernel import _frame_digest
from .hybrid_higher_context import WINDOWS,FORMAL_MINIMUM,POST_V2,_groups,_suffix,_aggregate,_period_bounds
from .hybrid_math import _stamp,digest,_snapshot_exact,_role_row,proximity,identity
from .hybrid_g12_prospective import prospective_layout


def evaluate(daily,*,asset,instrument,source,execution_frame,execution_frame_sha,
             execution_capture_at,analysis_at,synthetic,tick_size=None,tick_basis=None):
    """Owner-bound private/synthetic arithmetic; caller retains source authority."""
    if daily.get('asset')!=asset or daily.get('period')!='D1':
        raise ValueError('HIGHER_G12_SCOPE')
    f=daily['frame']; cap=pd.Timestamp(_stamp(daily['captured_at']))
    excap=pd.Timestamp(_stamp(execution_capture_at));now=pd.Timestamp(_stamp(analysis_at))
    if cap!=excap or cap>now or _frame_digest(f)[1]!=daily['frame_sha256'] or _frame_digest(execution_frame)[1]!=execution_frame_sha:
        raise ValueError('HIGHER_G12_FRAME_CAPTURE')
    if _frame_digest(f.loc[execution_frame.index])[1]!=execution_frame_sha:
        raise ValueError('HIGHER_G12_D1_PARITY')
    if len(execution_frame)!=250 or not execution_frame.index.equals(pd.date_range(end=execution_frame.index[-1],periods=250,freq='D')):
        raise ValueError('HIGHER_G12_D1_PREFIX')
    receipts=daily.get('receipt_sha256s')
    if not receipts or not all(type(x)is str and len(x)==64 and set(x)<=set('0123456789abcdef') for x in receipts):
        raise ValueError('HIGHER_G12_RECEIPT')
    last=execution_frame.index[-1];desired=last.date()
    start=date.fromisoformat(daily['scope_start']);upper=date.fromisoformat(daily['scope_upper'])
    if (not synthetic and start<POST_V2) or not start<=desired<=upper or upper>(cap-pd.Timedelta(minutes=2)).date()-timedelta(days=1):
        raise ValueError('HIGHER_G12_TIME')
    valid=set(f.index.tz_convert('UTC').date);invalid={date.fromisoformat(i)for i in daily['invalid_labels']}
    if any(t!=t.normalize() or not start<=t.date()<=upper for t in f.index.tz_convert('UTC')) or valid&invalid or len(invalid)!=len(daily['invalid_labels']) or any(not start<=t<=upper for t in invalid):
        raise ValueError('HIGHER_G12_LABELS')
    # D1 local prefix must be the newest eligible completed observation.
    if desired!=max(valid):raise ValueError('HIGHER_G12_NONCURRENT')
    bar=execution_frame.iloc[-1];ind=compute_indicators(execution_frame)
    atr=float(ind.atr20.iloc[-1]);previous=float(ind.atr20_prev.iloc[-1])
    sid=digest([instrument,source,'D1',execution_capture_at,execution_frame_sha])
    known=[];summaries={};counts=Counter()
    for period in ('W1','MN'):
        a,b=_period_bounds(period,desired);wanted=b if b<=desired else a-timedelta(days=1)
        groups=_groups(period,start,desired,valid,invalid);suffix=_suffix(groups,WINDOWS[period])
        rec={'period':period,'trailing_groups':len(suffix),'expected_last':wanted.isoformat(),'status':'INSUFFICIENT_WARMUP_OR_EXPECTED_GROUP_UNPROVED','known_roles':0}
        summaries[period]=rec
        if len(suffix)<FORMAL_MINIMUM[period] or suffix[-1][1]!=wanted:continue
        elapsed=pd.date_range(wanted+timedelta(days=1),desired,tz='UTC')
        if not elapsed.isin(f.index).all():
            rec['status']='ELAPSED_DAILY_ROLE_CONTINUITY_UNPROVED';continue
        x=_aggregate(f,suffix);root,oracle,audits=_snapshot_exact(x,period);raw=root[0]
        roles=Counter((str(q['zone'].zone_id),str(q['zone'].zone_version),tuple(_stamp(t)for t in q['zone'].anchor_dates))for q in raw if q['method']=='horizontal')
        after=f.loc[elapsed,'close']
        for q in raw:
            if q['method']!='horizontal':continue
            z=q['zone'];key=(str(z.zone_id),str(z.zone_version),tuple(_stamp(t)for t in z.anchor_dates))
            if roles[key]!=1:counts['DUPLICATE_HIGHER_IDENTITY']+=1;continue
            proof,_=_role_row(q,audits.get(z),oracle[2],x)
            if proof is None:counts['HIGHER_ROLE_UNPROVED']+=1;continue
            role=proof['role_kind'];lo,hi=float(z.zone_lower),float(z.zone_upper)
            if ((after<lo) if role=='support'else(after>hi)).any():
                counts['ELAPSED_D1_ADVERSE_CLOSE_ROLE_NOT_CURRENT']+=1;continue
            ident=identity(z,period,role)
            known.append(dict(period=period,kind=role,bounds=[lo,hi],identity=ident,
                       higher_frame_sha256=_frame_digest(x)[1],last_complete_group=wanted.isoformat(),
                       elapsed_daily_closes=len(after),stars=float(z.zone_stars),
                       exact_role_evidence={'role':role,'source_root':_stamp(x.index[-1]),
                           'zone_role_status':z.role_status,'zone_confirmation':_stamp(z.confirmed_at),
                           'anchor_confirmations':[_stamp(v)for v in z.anchor_confirmation_dates],
                           'higher_frame_sha256':_frame_digest(x)[1]}))
            rec['known_roles']+=1
        rec['status']='INDEPENDENT_CURRENT_CONDITIONAL_ROLES'
    rows=[]
    for item in known:
        lo,hi=item['bounds'];role=item['kind'];side='long'if role=='support'else'short';strategy='G1'if side=='long'else'G2'
        pr=proximity(lower=lo,upper=hi,role=role,price=float(bar.close),low=float(bar.low),high=float(bar.high),atr=atr)
        counts[strategy+'|'+pr['status']]+=1
        if not pr['approach']:continue
        structure=digest([instrument,source,item['period'],item['identity']])
        layout=prospective_layout(instrument=instrument,period='D1',direction=side,lower=lo,upper=hi,current_close=float(bar.close),atr_prior=previous,tick_size=tick_size,tick_basis=tick_basis)
        row=dict(schema='GDT_HIGHER_G12_CONDITIONAL_V1',snapshot_id=sid,candidate_id=digest([sid,strategy,item['identity'],side]),
                 structure_id=structure,strategy=strategy,direction=side,origin_period=item['period'],observation_period='D1',
                 evidence_A=item,evidence_B=pr,reference_layout=layout,phase='APPROACH_OBSERVED',
                 execution_frame_sha256=execution_frame_sha,source_daily_frame_sha256=daily['frame_sha256'],
                 source_receipts_sha256=digest(receipts),market_label=_stamp(last),
                 M5='LOCKED',publication='BLOCKED_PRIVATE_ONLY',synthetic=synthetic,
                 stage_score=None,score_authority=False,global_first_obstacle=None,effective_target=None,reference_RR=None,formal=None,actual_fill=None)
        row['receipt_sha256']=digest(row);rows.append(row)
    return dict(status='CURRENT_HIGHER_G12_CONDITIONAL_ONLY',periods=summaries,counts=dict(counts),
                conditional_candidate_count=len(rows),score_authority=False,M5='LOCKED'),rows


def score_details(rows,*,execution_frame,execution_frame_sha,instrument,source,captured_at,synthetic):
    """New same-event score producer; only exact A/B proof, not past outcomes.

    No historical reaction increment, directional confluence, target or actual
    timing imported from this higher A. Old formula runs once for the new
    candidate as a comparator; stage-specific owner atoms are separate.
    """
    from .hybrid_math import _assess_math,PERIODS
    from .hybrid_candidate_detail import build as detail
    from .hybrid_stage_evidence import build as facts,attach_ownership
    from .hybrid_conditional_plan import build as plan
    if _frame_digest(execution_frame)[1]!=execution_frame_sha:raise ValueError('HIGHER_G12_SCORE_FRAME')
    sid=digest([instrument,source,'D1',captured_at,execution_frame_sha]);last=_stamp(execution_frame.index[-1])
    b=execution_frame.iloc[-1];atr=float(compute_indicators(execution_frame).atr20.iloc[-1])
    scored=[]
    for e in rows:
        a=e['evidence_A'];ident=a['identity'];side=e['direction'];role=a['kind'];cid=e['candidate_id']
        dynamic=e.get('schema')=='GDT_W1_DYNAMIC_G12_CONDITIONAL_V1'
        if dynamic:
            from .hybrid_higher_dynamic_g12 import verify_current_projection
            if synthetic is not True or not verify_current_projection(e,execution_frame):raise ValueError('HIGHER_G12_DYNAMIC_PROJECTION_BINDING')
        elif e.get('schema')!='GDT_HIGHER_G12_CONDITIONAL_V1':raise ValueError('HIGHER_G12_SCORE_SCHEMA')
        method=a['method'] if dynamic else 'horizontal'
        lo,hi=a['bounds'];pr=proximity(lower=lo,upper=hi,role=role,price=float(b.close),low=float(b.low),high=float(b.high),atr=atr)
        if not (e['receipt_sha256']==digest({k:v for k,v in e.items()if k!='receipt_sha256'})
                 and e['snapshot_id']==sid and e['execution_frame_sha256']==execution_frame_sha
                 and e['market_label']==last and e['synthetic'] is synthetic and e['M5']=='LOCKED'
                 and e['publication']=='BLOCKED_PRIVATE_ONLY' and e['score_authority'] is False
                 and e['origin_period'] in ('W1','MN') and e['origin_period']==a['period']
                 and ident[3]==role and side==('long'if role=='support'else'short')
                 and e['strategy']==('G1'if side=='long'else'G2')
                 and cid==digest([sid,e['strategy'],ident,side]) and pr==e['evidence_B'] and pr['approach']
                 and e['structure_id']==digest([instrument,source,a['period'],ident])
                 and a['exact_role_evidence']['higher_frame_sha256']==a['higher_frame_sha256']):
            raise ValueError('HIGHER_G12_SCORE_BINDING')
        row={'lane':'SYNTHETIC_ONLY'if synthetic else'PRIVATE_CONDITIONAL_DEVELOPMENT',
             'source_receipt':'SYNTHETIC_FIXTURE' if synthetic else execution_frame_sha,
             'legal_source':True,'basic_data_usable':True,'pool':'global','instrument_id':instrument,'symbol':instrument,
             'candidate_id':cid,'snapshot_id':sid,'timeframe':'D1','method':'G','direction':side,'lifecycle':'UNKNOWN',
             'local_geometry':True,'independent_anchor':True,'current_role':True,'technical_stage':'APPROACH_OBSERVED',
             'quality_checks':dict.fromkeys(('zone','trigger','confirm','confirmation_body','confirmation_distance')),
             'period_directions':dict.fromkeys(PERIODS),'reference_RR':None,'reference_target_valid':None,
             'reference_protection_valid':None,'reference_basis':'UNKNOWN','attention_interval':None,'attention_same_event':None,
             'age_complete_bars':None,'position_label':method,'signal_label':e['strategy']+' / HIGHER_A_CURRENT_APPROACH'}
        ref={'scope':'PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY','reference_current_close':float(b.close),
             'score_authority':False,'prospective_layout':e['reference_layout'],'nearest_known_local_obstacle':None}
        score=_assess_math(row,threshold=70)
        item=detail(score=score,strategy=e['strategy'],physical_id=digest([e['structure_id'],e['strategy'],side]),
            structure_id=e['structure_id'],origin_period=a['period'],market_label=last,captured_at=captured_at,synthetic=synthetic,position_type=method,
            phase='APPROACH_OBSERVED',original_role=role,current_role=True,b_nominal=last,a_nominal=a['last_complete_group'],
            current_close=float(b.close),layout_bounds=[lo,hi],structure_edge=lo if side=='long'else hi,conditional_reference=ref,
            stage_score_evidence=facts(candidate_id=cid,strategy=e['strategy'],row=row,position_original_role=True,proximity=pr))
        attach_ownership(item,source=source,frame_sha=execution_frame_sha,zone_key=ident,anchors=ident[4],
            origin_role_material=a['exact_role_evidence'],frame=execution_frame,signal_indices=(len(execution_frame)-1,),proximity=pr,proximity_atr=atr)
        item['higher_g12_role_receipt']=e
        if dynamic:
            item['projection_model']=a['model']
            item['projection_at']=a['projection_at']
        item['conditional_plan']=plan(item)
        scored.append(item)
    if len({r['candidate_id']for r in scored})!=len(scored):raise ValueError('HIGHER_G12_SCORE_DUPLICATE')
    return scored
