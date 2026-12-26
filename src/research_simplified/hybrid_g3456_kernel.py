"""Portable nominal G3–G6 current replay, synthetic entry only until owner enrolled.

Same frozen A/B/C/D functions as exact G18/G19 studies; separate source binding.
No source acquisition, publication, historical known clock or broker tick claim.
"""
from __future__ import annotations
from collections import Counter
from dataclasses import dataclass
from copy import deepcopy
from math import isfinite
import pandas as pd
from .hybrid_current_kernel import _frame_digest
from .hybrid_math import (_stamp, _snapshot_exact, _role_row, digest, summary,
                          _basis, _advance, _interval_breakout, _replay, _stage,
                          _assess_math, validate_definition)
from src.indicators import compute_indicators

STRATEGIES=('G3','G4','G5','G6')

@dataclass(frozen=True)
class Scope:
    instrument_id:str
    source_id:str
    timeframe:str
    captured_at:str
    frame_digest:str

class PrefixCache:
    """Private in-process exact mathematical cache, not an admission gate."""
    def __init__(self,frame,scope):
        self.frame=frame.copy(deep=True);self.scope=scope;self.cache={};self.requests=0
        if _frame_digest(frame)[1]!=scope.frame_digest:raise ValueError('HYBRID_G3456_DIGEST')
    def root(self,i):
        if not 19<=i<len(self.frame):raise ValueError('HYBRID_G3456_ROOT')
        self.requests+=1
        if i not in self.cache:self.cache[i]=_snapshot_exact(self.frame.iloc[max(0,i-249):i+1],self.scope.timeframe)
        return deepcopy(self.cache[i])


def _compute(cache,tick,*,synthetic):
    """Internal math. Owner must verify captured precision before actual use."""
    validate_definition()
    s=cache.scope;f=cache.frame;n=len(f)
    if n<60 or s.timeframe not in ('D1','H4'):raise ValueError('HYBRID_G3456_HISTORY')
    ind=compute_indicators(f)
    active={};retired=set();consumed=set();seen=set();counts=Counter();methods=Counter()
    strats={p:Counter() for p in STRATEGIES};scores={p:[] for p in STRATEGIES}
    start=max(19,n-31)
    for j in range(start,n):
        root,oracle,audits=cache.root(j);rows=root[0];exact=oracle[2];prefix=f.iloc[max(0,j-249):j+1]
        raw_keys=Counter((x['method'],str(x['zone'].zone_id),tuple(_stamp(t) for t in x['zone'].anchor_dates)) for x in rows)
        records={};ambiguous=set()
        for r in rows:
            z=r['zone'];m=r['method'];counts['A_ROOT_ROW_OBSERVATIONS']+=1
            if raw_keys[m,str(z.zone_id),tuple(_stamp(t) for t in z.anchor_dates)]!=1:
                methods[m+'|A_AMBIGUOUS_IDENTITY']+=1;continue
            q,reason=_role_row(r,audits.get(z),exact,prefix);methods[m+'|'+reason]+=1
            if q is None:continue
            d='long' if q['role_kind']=='resistance' else 'short';family='G5' if d=='long' else 'G6'
            strats[family]['A_LOCAL_ORIGINAL_ROLE_PROVED']+=1
            lineage,key,_=_basis(q,s)
            if lineage in consumed or key in retired:continue
            if key in records or key in ambiguous:
                records.pop(key,None);ambiguous.add(key);counts['A_DUPLICATE_SCOPE']+=1;continue
            records[key]=active.get(key,{'q':q,'idx':j,'lineage':lineage,'bounds':(float(z.zone_lower),float(z.zone_upper)), 'left_censored':j==start})
        old=set(active);_advance(active,retired,records);counts['A_OBSERVED_NEW_VERSION']+=len(set(active)-old)
        counts['A_RETIRED_VERSION']+=len(old-set(active))
        if j==n-1 or tick is None:continue
        for key,r in list(active.items()):
            if r['lineage'] in consumed:continue
            d='long' if r['q']['role_kind']=='resistance' else 'short';family='G5' if d=='long' else 'G6';lo,hi=r['bounds']
            i,why=_interval_breakout(f,ind,left=j,right=j+1,lower=lo,upper=hi,direction=d,instrument=s.instrument_id,timeframe=s.timeframe,tick=tick)
            strats[family][why]+=1
            if i is None:
                if why=='B_ATR_UNKNOWN':retired.add(key);active.pop(key,None)
                continue
            consumed.add(r['lineage']);active.pop(key,None)
            state=_replay(f,ind,freeze_idx=r['idx'],lower=lo,upper=hi,direction=d,instrument=s.instrument_id,timeframe=s.timeframe,tick=tick)
            if state['breakout_idx']!=i:counts['B_PREFIX_PARITY_UNPROVED']+=1;continue
            phase=_stage(state,d,n-1)
            if phase is None:counts['PHASE_UNKNOWN']+=1;continue
            strategy=phase['strategy'];pc=strats[strategy];pc['PHASE_ROWS']+=1;pc['MODELED_STATE_'+state['status']]+=1
            if strategy in ('G3','G4'):pc['C_FIRST_CONFIRMED']+=1;pc['EARLY_PHASE_REPLACED_BY_C']+=1
            if state['second_idx'] is not None:pc['D_SECOND_LAYOUT_OBSERVED']+=1
            if state['status'] not in ('ACTIVE','OBSERVE'):
                pc['TERMINAL_NOT_CURRENT_CANDIDATE']+=1;continue
            physical=digest([s.instrument_id,s.source_id,s.timeframe,r['lineage'],key,_stamp(f.index[i]),'CURRENT_NOMINAL_A_B'])
            if physical in seen:raise ValueError('HYBRID_G3456_DUPLICATE_PHASE')
            seen.add(physical);cid=digest([physical,strategy,phase['phase'],_stamp(f.index[phase['signal_idx']])])
            # The actual product readers both preserve current role unknown.
            # D1 confluence is a same-nominal-event root, not today's bias.
            dirs={'MN':None,'W1':None,'D1':cache.root(phase['signal_idx'])[0][2] if s.timeframe=='D1' else None}
            row={'lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CONDITIONAL_DEVELOPMENT',
                  'source_receipt':'SYNTHETIC_FIXTURE' if synthetic else s.frame_digest,
                  'legal_source':True,'basic_data_usable':True,'pool':'global',
                  'instrument_id':s.instrument_id,'symbol':s.instrument_id,'candidate_id':cid,
                  'snapshot_id':digest([s.instrument_id,s.source_id,s.timeframe,s.captured_at,s.frame_digest]),
                  'timeframe':s.timeframe,'method':'G','direction':d,'lifecycle':'UNKNOWN',
                  'local_geometry':True,'independent_anchor':True,'current_role':None,
                  'technical_stage':phase['technical_stage'],
                  'quality_checks':{'zone':None,'trigger':True,'confirm':phase['confirm'],'confirmation_body':phase['body'],'confirmation_distance':phase['distance']},
                  'period_directions':dirs,'reference_RR':None,'reference_target_valid':None,'reference_protection_valid':None,
                  'reference_basis':'UNKNOWN','attention_interval':None,'attention_same_event':None,'age_complete_bars':None,
                  'position_label':'horizontal','signal_label':strategy+' / '+phase['phase']}
            # Original stage5 overlay: same 70 scoring arithmetic, 60 display
            # threshold for G5/G6 only, never infer qualification from upper bound.
            scores[strategy].append(_assess_math(row,threshold=70));pc['CURRENT_MODELED_PHASE']+=1
    stats={}
    for p,vals in scores.items():
        threshold=60 if p in ('G5','G6') else 70
        stats[p]=summary(vals)|{'threshold':threshold,
            'at_display_threshold':sum(not v['blocked_reasons'] and v['score_lower']>=threshold for v in vals),
            'status':'MODELED_CURRENT_ONLY' if tick is not None else 'NOT_RUN_B_C_D_PRECISION_UNKNOWN'}
    if _frame_digest(f)[1]!=s.frame_digest:raise ValueError('HYBRID_G3456_FRAME_CHANGED')
    return {'schema':'HYBRID_G3456_KERNEL_V1','lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT',
            'period':s.timeframe,'M5':'LOCKED','methods':dict(methods),'counts':dict(counts),'strategy_counts':{p:dict(c) for p,c in strats.items()},
            'scores':stats,'actual_age':None,'historical_actual_known_at':None,'reference_RR':None,'formal':None,
            'actual_capture_at':None if synthetic else s.captured_at,
            'precision':'SYNTHETIC_ASSUMED_NOT_BROKER' if synthetic and tick is not None else 'UNKNOWN' if tick is None else 'OWNER_CONDITIONAL_QUANTUM',
            'left_censor':'FIRST_OBSERVED_NOT_TRUE_BIRTH','current_model_phase_count':len(seen),
            'cache':{'requests':cache.requests,'unique_prefixes':len(cache.cache)},'raw_prices_returned':False,
            'whole_market_scan':False,'publication':'BLOCKED_PRIVATE_ONLY','actual_0830':'NOT_RUN'}


def run_registered_current(owner_id,capture_metadata):
    # No source owner exists yet, arbitrary callbacks never grant admission.
    raise PermissionError('HYBRID_G3456_CURRENT_OWNER_NOT_REGISTERED')


def run_synthetic(frame,*,fixture_id,period,captured_at,assumed_tick=None):
    if type(fixture_id)is not str or not fixture_id.startswith('SYNTHETIC_') or period not in ('D1','H4'):
        raise ValueError('HYBRID_G3456_SYNTHETIC_SCOPE')
    labels,h=_frame_digest(frame)
    if labels[-1]>_stamp(captured_at):raise ValueError('HYBRID_G3456_CAPTURE')
    if assumed_tick is not None and (type(assumed_tick) not in (float,int) or not isfinite(assumed_tick) or assumed_tick<=0):
        raise ValueError('HYBRID_G3456_SYNTHETIC_TICK')
    delta=pd.Timedelta(days=1) if period=='D1' else pd.Timedelta(hours=4)
    if any(b-a!=delta for a,b in zip(frame.index,frame.index[1:])):raise ValueError('HYBRID_G3456_GAP')
    scope=Scope(fixture_id,'SYNTHETIC_FIXTURE',period,_stamp(captured_at),h)
    return _compute(PrefixCache(frame,scope),assumed_tick,synthetic=True)
