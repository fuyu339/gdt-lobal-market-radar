"""Private G phase-local Attention evidence, never score authority."""
from math import isfinite,fsum
from re import fullmatch
import pandas as pd
from .hybrid_current_kernel import _frame_digest
from .hybrid_math import _stamp,digest,_stage,_partial_R,_tr_atr,_c,_interval
from src.production.g import standard_retest_components

class PhaseAttention:
    def __init__(self,cache):
        self.cache=cache
        self.by_event={}
        self.d01_by_event={}
    def calculate(self,item,record,state,phase,projection,*,synthetic=False):
        f=self.cache.frame;s=self.cache.scope;n=len(f)
        strategy=item['strategy'];direction=item['direction']
        b=state['breakout_idx'];c=state['first_idx'];a=record['idx']
        early=strategy in ('G5','G6')
        signal=b if early else c
        if (strategy not in ('G3','G4','G5','G6') or direction!=('long' if strategy in ('G3','G5') else 'short')
            or item['snapshot_id']!=digest([s.instrument_id,s.source_id,s.timeframe,s.captured_at,s.frame_digest])
            or item['instrument_id']!=s.instrument_id or item['execution_period']!=s.timeframe
            or item['phase']!=phase['phase'] or _stage(state,direction,n-1)!=phase
            or state['status']!=('OBSERVE' if early else 'ACTIVE')
            or record['role']!=('resistance' if direction=='long' else 'support')
            or not (type(a)is int and type(b)is int and type(signal)is int and 19<=a<b<=signal<n)
            or (c is not None if early else not b<c)
            or item['actual_capture_at'] not in (None,s.captured_at)
            or item['A_nominal_observation']!=_stamp(f.index[a])
            or item['B_nominal_observation']!=_stamp(f.index[b])
            or item['C_nominal_observation']!=(None if early else _stamp(f.index[c]))
            or item['current_market_label']!=_stamp(f.index[-1])):
            raise ValueError('G_PHASE_ATTENTION_BINDING')
        delta=pd.Timedelta(hours=4) if s.timeframe=='H4' else pd.Timedelta(days=1)
        if not f.iloc[:signal+1].is_closed.eq(True).all() or pd.Timestamp(_stamp(f.index[signal]))+delta>pd.Timestamp(_stamp(s.captured_at)):
            raise ValueError('G_PHASE_ATTENTION_INCOMPLETE')
        if signal not in self.by_event:
            prefix=f.iloc[max(0,signal-249):signal+1]
            _,(_,points,_),_=self.cache.root(signal)
            atr=_tr_atr(prefix)[-1][-1]
            # Retain dimensionless arithmetic inputs, not price rows. These
            # let the report independently reproduce the frozen score buckets.
            r=_partial_R(prefix,points,atr);closes=tuple(map(float,prefix.close.iloc[-20:]))
            mean=fsum(closes)/20
            slope=fsum((i-9.5)*(v-mean) for i,v in enumerate(closes))/fsum((i-9.5)**2 for i in range(20))
            k=abs(slope)*20/atr if atr is not None and isfinite(atr) and atr>0 else None
            self.by_event[signal]=(_frame_digest(prefix)[1],atr,r,k)
        ph,atr,r,k=self.by_event[signal]
        C=None;distance=None
        if not early:
            lo,hi=map(float,projection(c)['bounds'] if projection is not None else record['bounds'])
            if not(0<lo<=hi and isfinite(hi)) or standard_retest_components(f.iloc[c],direction=direction,lower=lo,upper=hi)['standard'] is not True:
                raise ValueError('G_PHASE_ATTENTION_C_RETEST_UNPROVED')
            price=float(f.close.iloc[c]);distance=max(0.,lo-price,price-hi);C=_c(distance,atr)
        R=_interval([r['R_structure'],r['R_slope'],None],[.4,.3,.3])
        q={'schema':'GDT_PRIVATE_G_PHASE_ATTENTION_V1','candidate_id':item['candidate_id'],'snapshot_id':item['snapshot_id'],
           'physical_id':item['physical_id'],'strategy':strategy,'phase':phase['phase'],'source_period':s.timeframe,
           'source_frame_sha256':s.frame_digest,'event_prefix_sha256':ph,'signal_nominal':_stamp(f.index[signal]),
           'stage_role_scope':'G_EARLY_NEW_ROLE_UNPROVED' if early else 'G_FIRST_RETEST_C_CONDITIONAL_ONLY',
           'C':C,'T':None,'R_structure':r['R_structure'],'R_slope':r['R_slope'],'R_retracement':None,
           'R_interval':R,'S_interval':_interval([C,None,R],[.4,.3,.3]),'Attention':None,
           'current_role_verified':None,'historical_actual_known_at':None,'score_authority':False,
           'independent_incremental_atom_proved':False,'formal_eligible':False,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
           'event_scalar_replay':{'scope':'EXACT_B_OR_C_PREFIX_ARITHMETIC_ONLY','U':r['U'],'D':r['D'],
               'absolute_slope20_over_ATR':k,'event_ATR':atr,'C_distance_over_ATR':None if distance is None or not atr else distance/atr}}
        # D01 is a separately frozen research definition. On a synthetic
        # event only, independently recompute at B (early) or C (confirmed)
        # and retain its conditional R contribution; never populate the
        # original R_retracement, Attention or score from this hypothesis.
        if synthetic:
            if signal not in self.d01_by_event:
                try:
                    from .hybrid_d01_event_diagnostic import synthetic_d01_at
                except ModuleNotFoundError as exc:
                    # Public delivery does not export the separately frozen
                    # private D01 research adapter. Do not fail the actual
                    # frozen G arithmetic or invent a synthetic R score.
                    if exc.name!=__package__+'.hybrid_d01_event_diagnostic':raise
                    self.d01_by_event[signal]={'status':'NOT_RUN_PRIVATE_RESEARCH_ADAPTER_ABSENT'}
                else:
                    try:self.d01_by_event[signal]=synthetic_d01_at(f,s,signal)
                    except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError):
                        self.d01_by_event[signal]=None
            d01=self.d01_by_event[signal]
            if d01 is not None and d01.get('status')=='NOT_RUN_PRIVATE_RESEARCH_ADAPTER_ABSENT':
                q['synthetic_d01_research_status']=d01['status']
            elif d01 is not None:
                if d01.get('event_prefix_sha256')!=ph or d01.get('signal_nominal')!=q['signal_nominal']:
                    raise ValueError('G_PHASE_D01_PREFIX_BINDING')
                rr=_interval([r['R_structure'],r['R_slope'],d01['research_R_retracement']],[.4,.3,.3])
                q.update(synthetic_d01_research=d01,synthetic_d01_R_interval=rr,
                    synthetic_d01_S_interval=_interval([C,None,rr],[.4,.3,.3]))
        q['attention_evidence_sha256']=digest(q)
        return q

def verify_report_attention(detail, *, frame_sha=None):
    """Validate the retained phase arithmetic and event/source binding.

    This is bucket/interval replay from producer scalars, NOT recomputation
    of pivots, source admission, independent statistical or score authority.
    Historic rows without this newly retained material remain unverified.
    """
    v=detail.get('conditional_g_phase_attention')
    if not isinstance(v,dict):return False
    try:
        strategy=detail['strategy'];early=strategy in ('G5','G6')
        material=v['event_scalar_replay'];period=detail['execution_period']
        h=v['source_frame_sha256']
        # Report ingress must identify a real completed B/C phase, not
        # merely agree with the scalar receipt's resealed labels.
        if period not in ('H4','D1') or not all(isinstance(x,str) and fullmatch('[0-9a-f]{64}',x) for x in (h,v['event_prefix_sha256'])):return False
        a,b,signal,current=map(pd.Timestamp,(detail['A_nominal_observation'],detail['B_nominal_observation'],
             v['signal_nominal'],detail['current_market_label']))
        if any(pd.isna(t) or t.tzinfo is None for t in (a,b,signal,current)):return False
        if not(a<b<=signal<=current) or (signal!=b if early else not b<signal):return False
        if early and detail['C_nominal_observation'] is not None:return False
        captured=detail.get('actual_capture_at')
        if captured is not None:
            captured=pd.Timestamp(captured)
            if pd.isna(captured) or captured.tzinfo is None or current+pd.Timedelta(hours=4 if period=='H4' else 24)>captured:return False
        if (strategy not in ('G3','G4','G5','G6') or detail['direction']!=('long'if strategy in ('G3','G5')else'short')
            or v['schema']!='GDT_PRIVATE_G_PHASE_ATTENTION_V1' or v['attention_evidence_sha256']!=digest({k:x for k,x in v.items()if k!='attention_evidence_sha256'})
            or any(v[k]!=detail[k] for k in ('candidate_id','snapshot_id','physical_id','strategy','phase'))
            or v['source_period']!=period or frame_sha is not None and h!=frame_sha
            or v['signal_nominal']!=detail['B_nominal_observation'if early else'C_nominal_observation']
            or v['stage_role_scope']!=('G_EARLY_NEW_ROLE_UNPROVED'if early else'G_FIRST_RETEST_C_CONDITIONAL_ONLY')
            or v['M5']!='LOCKED' or v['publication']!='BLOCKED_PRIVATE_ONLY'
            or any(v[k] is not False for k in ('score_authority','independent_incremental_atom_proved','formal_eligible'))
            or any(v[k] is not None for k in ('T','R_retracement','Attention','current_role_verified','historical_actual_known_at'))
            or set(material)!={'scope','U','D','absolute_slope20_over_ATR','event_ATR','C_distance_over_ATR'} or material['scope']!='EXACT_B_OR_C_PREFIX_ARITHMETIC_ONLY'):
            return False
        from .hybrid_conditional_plan import _owned,_one
        atoms=_owned(detail)
        if not atoms or {t['observation_material']['source_frame_sha256'] for ts in atoms.values() for t in ts}!={h}:return False
        # Use the original B and C arithmetic gates: scalar C proximity
        # alone is not an independent proof of a valid first retest.
        from .hybrid_stage_score_v12 import _breakout_replay,_first_retest_replay
        _breakout_replay(detail,atoms.get('breakout_valid',[]))
        if not early:
            _first_retest_replay(detail,atoms.get('c_first_independent_retest',[]),atoms.get('breakout_valid',[]))
        observed=_one(atoms,'breakout_valid','G_BREAKOUT_B') if early else _one(atoms,'c_first_independent_retest','G_FIRST_RETEST_C')
        if not observed or observed['breakout_bar'if early else'first_retest_bar'][0][0]!=v['signal_nominal']:return False
        U,D=material['U'],material['D'];k=material['absolute_slope20_over_ATR'];cd=material['C_distance_over_ATR']
        if U is None or D is None:
            if U is not None or D is not None:return False
            rs=None
        elif type(U)is int and type(D)is int and U in (0,25,50,75,100) and D in (0,25,50,75,100) and U+D<=100:
            rs=max(U,D)
        else:return False
        def valid(x):return type(x)in(int,float) and isfinite(x) and x>=0
        event_atr=material['event_ATR']
        atr_valid=valid(event_atr) and event_atr>0
        if k is None:
            if atr_valid:return False # a completed 20-close prefix always computes R_slope
            sl=None
        elif valid(k) and atr_valid:sl=100 if k>=2 else 85 if k>=1.5 else 70 if k>=1 else 50 if k>=.5 else 30 if k>=.25 else 15
        else:return False
        if early:
            if cd is not None:return False
            c=None
        elif cd is None:
            if atr_valid:return False
            c=None
        elif valid(cd):
            # C role's original standard-retest token owns exact signal
            # close and final projected bounds. No current D close allowed.
            atr=material['event_ATR'];bar=observed['first_retest_bar'][0]
            bounds=observed['prefix_bounds'][-1];lo,hi=bounds
            close=float.fromhex(bar[-1])
            if not(valid(atr) and atr>0 and 0<lo<=hi and
                    cd==max(0.,lo-close,close-hi)/atr):return False
            c=_c(cd,1.)
        else:return False
        R=_interval([rs,sl,None],[.4,.3,.3])
        return (v['C']==c and v['R_structure']==rs and v['R_slope']==sl and v['R_interval']==R
                and v['S_interval']==_interval([c,None,R],[.4,.3,.3]))
    except (KeyError,TypeError,ValueError,IndexError,ArithmeticError,AttributeError):
        return False

def verify_report_d01(detail):
    """Synthetic D01 remains separate; replay its conditional interval."""
    try:
        if detail.get('lane')!='SYNTHETIC_ONLY' or not verify_report_attention(detail):return False
        a=detail['conditional_g_phase_attention'];v=a['synthetic_d01_research']
        from src.production.structure.d01_research_impulse import FROZEN_SHA
        from re import fullmatch
        period=detail['execution_period']
        if period not in ('H4','D1'):return False
        nominal=pd.Timestamp(a['signal_nominal'])
        if pd.isna(nominal) or nominal.tzinfo is None:return False
        derived=(nominal+pd.Timedelta(hours=4 if period=='H4' else 24)).isoformat()
        if (v.get('schema')!='GDT_SYNTHETIC_D01_EVENT_DIAGNOSTIC_V1'
            or v.get('definition_sha256')!=FROZEN_SHA
            or v.get('source_frame_sha256')!=a['source_frame_sha256']
            or v.get('derived_bar_end')!=derived
            or v.get('M5')!='LOCKED' or v.get('publication')!='BLOCKED_PRIVATE_ONLY'
            or not isinstance(v.get('d01_proof_sha256'),str) or not fullmatch('[0-9a-f]{64}',v['d01_proof_sha256'])
            or v.get('receipt_sha256')!=digest({k:x for k,x in v.items()if k!='receipt_sha256'})
            or v.get('event_prefix_sha256')!=a['event_prefix_sha256'] or v.get('signal_nominal')!=a['signal_nominal']
            or v.get('score_authority') is not False or v.get('formal_eligible') is not False):return False
        ratio=v['research_retracement_ratio'];score=v['research_R_retracement'];status=v['research_status']
        if status=='UNKNOWN':
            if ratio is not None or score is not None:return False
        elif status=='RESEARCH_NO_IDENTIFIABLE_RETRACEMENT':
            if type(score)is not int or score!=50 or (ratio is not None and (type(ratio)not in (float,int) or ratio!=0)):return False
        elif status=='RESEARCH_RETRACEMENT_COMPUTED':
            if type(ratio)not in (int,float) or not isfinite(ratio) or ratio<=0 or type(score)is not int:return False
            expected=100 if ratio<=.382 else 80 if ratio<=.5 else 60 if ratio<=.618 else 30 if ratio<=.786 else 0
            if score!=expected:return False
        else:return False
        rr=_interval([a['R_structure'],a['R_slope'],score],[.4,.3,.3])
        return a['synthetic_d01_R_interval']==rr and a['synthetic_d01_S_interval']==_interval([a['C'],None,rr],[.4,.3,.3])
    except (KeyError,TypeError,ValueError,IndexError,ArithmeticError,AttributeError):return False
