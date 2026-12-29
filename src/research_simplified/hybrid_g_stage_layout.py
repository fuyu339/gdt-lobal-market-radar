"""Private exact G3–G6 nominal stage and conditional invalidation geometry.

The frozen replay is the authority for B/C/D and the six-complete-bar life.
This receipt records the actual arithmetic and the current conditional watch
boundaries. No historical availability, new-role/formal grant, order or score.
"""
from math import isfinite
import pandas as pd
from .hybrid_math import _stamp,digest,_stage
from src.production.g import buffers,standard_retest_components


def calculate(cache,ind,item,record,state,phase,projection,tick):
    f=cache.frame;s=cache.scope;n=len(f);last=n-1
    side=item['direction'];sign=1 if side=='long'else -1
    strategy=item['strategy'];early=strategy in ('G5','G6');b=state['breakout_idx'];c=state['first_idx'];a=record['idx'];second=state['second_idx']
    if (strategy not in ('G3','G4','G5','G6') or side!=('long' if strategy in ('G3','G5')else'short')
        or record['role']!=('resistance'if side=='long'else'support')
        or item['snapshot_id']!=digest([s.instrument_id,s.source_id,s.timeframe,s.captured_at,s.frame_digest])
        or item['instrument_id']!=s.instrument_id or item['execution_period']!=s.timeframe
        or _stage(state,side,last)!=phase or item['phase']!=phase['phase']
        or state['status']!=('OBSERVE'if early else'ACTIVE') or not (type(a)is int and type(b)is int and 19<=a<b<=last)
        or (c is not None if early else not(type(c)is int and b<c<=last))
        or item['A_nominal_observation']!=_stamp(f.index[a]) or item['B_nominal_observation']!=_stamp(f.index[b])
        or item['C_nominal_observation']!=(None if early else _stamp(f.index[c]))
        or item.get('D_nominal_observation')!=(None if second is None else _stamp(f.index[second]))
        or item['current_market_label']!=_stamp(f.index[last]) or not f.iloc[a:last+1].is_closed.eq(True).all()):
        raise ValueError('G_STAGE_LAYOUT_BINDING')
    delta=pd.Timedelta(hours=4) if s.timeframe=='H4' else pd.Timedelta(days=1)
    if f.index[last]+delta>pd.Timestamp(_stamp(s.captured_at)):raise ValueError('G_STAGE_LAYOUT_INCOMPLETE')
    def bounds(i):
        lo,hi=map(float,projection(i)['bounds']if projection is not None else record['bounds'])
        if not 0<lo<=hi or not isfinite(hi):raise ValueError('G_STAGE_LAYOUT_BOUNDS')
        return lo,hi
    lo,hi=bounds(b);atr=float(ind.atr20_prev.iloc[b]);brk,sb,_=buffers(s.instrument_id,s.timeframe,tick,atr)
    original_far=hi if sign==1 else lo;opposite=lo if sign==1 else hi
    close=float(f.close.iloc[b]);clear=sign*(close-original_far);stop=opposite-sign*sb
    if (clear<brk or not 0<stop or stop!=state['stop'] or stop!=item['conditional_model_protection']
        or list(bounds(last))!=list(item['layout_geometry_bounds'])):raise ValueError('G_STAGE_LAYOUT_BREAKOUT_OR_STOP')
    B={'nominal_label':_stamp(f.index[b]),'observed_close':close,'far_boundary_at_B':original_far,
       'clearance':clear,'prior_ATR20':atr,'clearance_ATR':clear/atr,'frozen_breakout_buffer':brk,'effective_breakout':True}
    C=None;separated=False;replayed_second=None
    if not early:
        lo,hi=bounds(c);bar=f.iloc[c];atr_c=float(ind.atr20_prev.iloc[c]);far=hi if sign==1 else lo
        chk=standard_retest_components(bar,direction=side,lower=lo,upper=hi)
        hist=f.iloc[c-10:c];body=abs(float(bar.close)-float(bar.open));med=float((hist.close-hist.open).abs().median())
        body_ok=bool(body>=med and sign*(bar.close-bar.open)>0);distance=sign*(float(bar.close)-far);distance_ok=bool(distance>=.25*atr_c)
        if (chk['standard'] is not True or not (isfinite(atr_c) and atr_c>0) or len(hist)!=10
            or body_ok is not state['first_body'] or distance_ok is not state['first_distance']):raise ValueError('G_STAGE_LAYOUT_C_REPLAY')
        C={'nominal_label':_stamp(f.index[c]),'standard_retest_components':chk,'observed_close':float(bar.close),
            'zone_at_C':[lo,hi],'observed_body':body,'prior10_median_body':med,'body_check':body_ok,
            'close_clearance':distance,'prior_ATR20':atr_c,'quarter_ATR_distance_check':distance_ok}
        for j in range(c+1,last+1):
            lo,hi=bounds(j);bar=f.iloc[j]
            ret=standard_retest_components(bar,direction=side,lower=lo,upper=hi)
            if ret['standard'] is None:raise ValueError('G_STAGE_LAYOUT_D_UNKNOWN')
            if (bar.low>hi if sign==1 else bar.high<lo):separated=True
            elif ret['covered'] is True:
                if ret['standard'] is True and separated:
                    replayed_second=j;break
                separated=False
        if replayed_second!=second:raise ValueError('G_STAGE_LAYOUT_D_REPLAY')
    elif second is not None:raise ValueError('G_STAGE_LAYOUT_EARLY_D')
    signal=b if early else c;age=last-signal
    if age!=phase['age'] or not 0<=age<6:raise ValueError('G_STAGE_LAYOUT_LIFETIME')
    lo,hi=bounds(last);reverse=lo if sign==1 else hi;now=float(f.close.iloc[last])
    if sign*(now-reverse)<0 or sign*(now-stop)<=0:raise ValueError('G_STAGE_LAYOUT_CURRENT_INVALID')
    status=('WAIT_FIRST_RETEST_C'if early else 'SECOND_RETEST_D_ALREADY_OBSERVED'if second is not None
            else 'SEPARATION_OBSERVED_WAIT_INDEPENDENT_D'if separated else 'WAIT_SEPARATION_BEFORE_INDEPENDENT_D')
    out={'schema':'GDT_PRIVATE_G_STAGE_LAYOUT_V1','candidate_id':item['candidate_id'],'snapshot_id':item['snapshot_id'],
        'physical_id':item['physical_id'],'strategy':strategy,'direction':side,'phase':phase['phase'],'source_frame_sha256':s.frame_digest,
        'current_market_label':item['current_market_label'],'B':B,'C':C,'next_layout_state':status,
        'nominal_complete_bars_since_B_or_C':age,'complete_bars_until_sixth_close':6-age,
        'sixth_close_processed_before_expiry':True,'formal_signal_age':None,'historical_actual_known_at':None,
        'frozen_B_stop_touch_boundary':stop,'stop_touch_operator':'LOW_LE'if sign==1 else'HIGH_GE',
        'current_reverse_close_boundary':reverse,'reverse_close_operator':'CLOSE_LT'if sign==1 else'CLOSE_GT',
        'current_close_to_reverse_boundary':sign*(now-reverse),'current_close_to_frozen_stop':sign*(now-stop),
        'future_projection_must_be_rechecked':projection is not None,'D_already_observed':second is not None,
        'actual_fill':None,'formal_eligible':False,'score_authority':False,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
    return {**out,'receipt_sha256':digest(out)}


def verify(item):
    """Private daily rendering binds receipt to exact candidate and stage owner."""
    try:
        from .hybrid_conditional_plan import _owned,_one
        q=item['conditional_g_stage_layout'];a=_owned(item);b=_one(a,'breakout_valid','G_BREAKOUT_B');pr=_one(a,'protection_valid','CONDITIONAL_G_BREAKOUT_PROTECTION');basis=pr['layout_basis']
        c=_one(a,'c_first_independent_retest','G_FIRST_RETEST_C');early=item['strategy']in ('G5','G6');sign=1 if item['direction']=='long'else -1
        B=q['B'];C=q['C'];boundaries=b['breakout_boundary'];far=boundaries[1 if sign==1 else 0]
        # A resealed lifecycle label is not evidence of an independent D.
        # Replay the already retained B-protection/C prefix, then derive
        # separation and D from every subsequent closed bar and projection.
        from .hybrid_stage_score_v12 import _g_protection_replay
        _g_protection_replay(item,a.get('protection_valid',[]),a.get('breakout_valid',[]),a.get('c_first_independent_retest',[]))
        life=pr['nominal_lifecycle'];struct=life['structure_status']
        if early:
            if struct!='WAIT_FIRST_REACTION' or item.get('D_nominal_observation') is not None:return False
            expected='WAIT_FIRST_RETEST_C'
        else:
            prefix=pr['post_B_prefix'];projections=pr['prefix_bounds'];first=len(c['B_to_C_prefix'])
            separated=False;observed_D=None;replayed_structure='FIRST_REACTION_CONFIRMED'
            for row,zone in zip(prefix[first:],projections[first:]):
                label,*vals=row
                bar=pd.Series(dict(zip(('open','high','low','close'),map(float.fromhex,vals)))|{'is_closed':True})
                lo,hi=zone
                ret=standard_retest_components(bar,direction=item['direction'],lower=lo,upper=hi)
                if ret['standard'] is None:return False
                if (bar.low>hi if sign==1 else bar.high<lo):
                    separated=True;replayed_structure='LEFT_ZONE_AWAIT_SEPARATE_RETEST'
                elif ret['covered'] is True:
                    if ret['standard'] is True and separated:
                        observed_D=label;replayed_structure='SECOND_REACTION_OBSERVED';break
                    separated=False;replayed_structure='CONTINUOUS_OR_UNCONFIRMED_SECOND_CONTACT'
            if struct!=replayed_structure or item.get('D_nominal_observation')!=observed_D:return False
            expected=('SECOND_RETEST_D_ALREADY_OBSERVED' if observed_D is not None
                      else 'SEPARATION_OBSERVED_WAIT_INDEPENDENT_D' if separated
                      else 'WAIT_SEPARATION_BEFORE_INDEPENDENT_D')
        if not early:
            vals=tuple(float.fromhex(v)for v in c['first_retest_bar'][0][1:]);bar=pd.Series(dict(zip(('open','high','low','close'),vals))|{'is_closed':True})
            clo,chi=life['C_bounds'];clear=sign*(float(bar.close)-(chi if sign==1 else clo));body=abs(float(bar.close)-float(bar.open));med=life['C_prior10_median_body'];atr=life['C_prior_ATR']
            checks=standard_retest_components(bar,direction=item['direction'],lower=clo,upper=chi)
            if (C['observed_close']!=float(bar.close) or C['zone_at_C']!=[clo,chi] or C['standard_retest_components']!=checks
                or C['observed_body']!=body or C['prior10_median_body']!=med or C['prior_ATR20']!=atr
                or C['close_clearance']!=clear or C['body_check'] is not life['first_body']
                or C['quarter_ATR_distance_check'] is not life['first_distance']
                or C['body_check']!=bool(body>=med and sign*(bar.close-bar.open)>0)
                or C['quarter_ATR_distance_check']!=bool(clear>=.25*atr)):return False
        close=float.fromhex(b['breakout_bar'][0][4]);clr=sign*(close-far);current=item['layout_geometry_bounds'];stop=pr['frozen_model_stop'];now=item['reference_current_close'];reverse=current[0 if sign==1 else 1]
        return (q.get('schema')=='GDT_PRIVATE_G_STAGE_LAYOUT_V1' and q.get('M5')=='LOCKED' and q.get('publication')=='BLOCKED_PRIVATE_ONLY'
            and q.get('receipt_sha256')==digest({k:v for k,v in q.items()if k!='receipt_sha256'})
            and all(q[k]==item[k]for k in ('candidate_id','snapshot_id','physical_id','strategy','direction','phase','current_market_label'))
            and {t['observation_material']['source_frame_sha256']for ts in a.values()for t in ts}=={q['source_frame_sha256']}
            and B['nominal_label']==item['B_nominal_observation'] and B['observed_close']==close and B['far_boundary_at_B']==far
            and B['clearance']==clr and B['prior_ATR20']==b['prior_ATR'] and B['frozen_breakout_buffer']==b['original_buffer']
            and clr>=b['original_buffer'] and B['effective_breakout'] is True and B['clearance_ATR']==clr/b['prior_ATR']
            and (C is None and c is None if early else C['nominal_label']==item['C_nominal_observation']==c['first_retest_bar'][0][0]
                and C['standard_retest_components']['standard'] is True)
            and q['frozen_B_stop_touch_boundary']==stop==item['conditional_model_protection']
            and q['current_reverse_close_boundary']==reverse and q['current_close_to_reverse_boundary']==sign*(now-reverse)
            and q['current_close_to_frozen_stop']==sign*(now-stop) and q['future_projection_must_be_rechecked']==(basis['projection_kind']=='DYNAMIC_CURRENT_ONLY')
            and q['stop_touch_operator']==('LOW_LE'if sign==1 else'HIGH_GE') and q['reverse_close_operator']==('CLOSE_LT'if sign==1 else'CLOSE_GT')
            and type(q['nominal_complete_bars_since_B_or_C'])is int and 1<=q['complete_bars_until_sixth_close']<=6
            and q['nominal_complete_bars_since_B_or_C']==life['phase_age']
            and q['next_layout_state']==expected
            and q['nominal_complete_bars_since_B_or_C']+q['complete_bars_until_sixth_close']==6
            and q['sixth_close_processed_before_expiry'] is True and q['D_already_observed']==(item.get('D_nominal_observation')is not None)
            and q['formal_signal_age'] is None and q['historical_actual_known_at'] is None and q['actual_fill'] is None
            and q['formal_eligible'] is False and q['score_authority'] is False)
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,ArithmeticError):return False
