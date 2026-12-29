"""Generated exact pure arithmetic from audited historical functions.

No price source owner, API, private result or market report dependency.
Source bodies verified by scripts/build_hybrid_math.py in full development
repository. This static runtime is used identically on Mac and cloud.
"""
from collections import Counter, defaultdict
from hashlib import sha256
from math import isfinite
from pathlib import Path
from statistics import mean, median
from types import SimpleNamespace
import json,re,math
import pandas as pd
from src.indicators import compute_indicators
from src.patterns import pinbar, engulfing
from src.production.structure import production_pivots, direction_and_R, position_C
from src.production.structure.automatic import _automatic_candidates
from src.production.structure.reviewer import oracle, independent_geometry_signature, _tr_atr
from src.production.structure.role_audit import audit_horizontal_role
from src.production.structure.calculation import METHODS
from src.production.pa import _combined, _pattern_metrics, _distance
from src.production.g import buffers, standard_retest_components
from . import score as old_score
from .score import (ALLOWED, LANES, CHECKS, LIFECYCLE, PERIODS, STAGES, TERMINAL,
    LEGACY_THRESHOLD, FROZEN_SHA, TRANSPORT, TRANSPORT_SHA, display_policy,
    evidence_metadata, _freeze, _nonempty, _tri, _fact, _num, _bound, _sum, _grade)
PRICE=('open','high','low','close')

def validate_definition():
    if sha256(Path(old_score.__file__).read_bytes()).hexdigest()!='9f1b369672062b1b6e1399d0d2fd9a3d7f928640f1dd11e612451f47a8693b8c':
        raise ValueError('HYBRID_SCORE_SOURCE_PIN')
    # The existing score module checks the actual frozen score, transport,
    # display and evidence metadata files in their respective operations.
    _freeze()


# product_current_eurjpy_snapshot._stamp sha256:6f6836e1bf6ad4f89eac720d096376fdcf3debb41237d67707599be75a95e874
def _stamp(v):
    x=pd.Timestamp(v)
    if pd.isna(x) or x.tzinfo is None:raise ValueError('PRODUCT_AWARE_CAPTURE_CLOCK')
    return x.tz_convert('UTC').isoformat()


# product_current_eurjpy_snapshot._root sha256:79752cbbcbca07dd937669745d88c60c9d9e26177681a84f47f8a9e162e118d1
def _root(frame,index):
    # Exact same original max250 local geometry scope; no old source adapter.
    q=frame.iloc[max(0,index-249):index+1].copy()
    rows,stats,direction=snapshot(q,frame.attrs['timeframe'])
    counts=Counter();valid=[]
    for info in rows:
        m=info['method'];z=info['zone']
        counts[m+'|DETECTED']+=1
        if info['geometry']is True and info['anchor']is True:counts[m+'|INDEPENDENT_GEOMETRY']+=1
        else:counts[m+'|GEOMETRY_UNKNOWN']+=1
        if m!='horizontal':
            counts[m+'|ROLE_NOT_INDEPENDENT_CURRENTLY_PROVED']+=1;continue
        a=audit_horizontal_role(q,z)
        state= str(a.expected_status or 'UNKNOWN');counts[m+'|AUDIT_'+a.state+'_'+state]+=1
        if info['geometry']is True and info['anchor']is True and a.state=='MATCH' and state=='VALID' and a.expected_role in ('support','resistance'):
            counts[m+'|CURRENT_RECONSTRUCTED_ROLE']+=1;valid.append((z,a.expected_role))
        elif a.state=='MATCH'and state in ('INVALID','EXPIRED','FAILED_BREAK','CONVERSION_EXPIRED'):
            counts[m+'|KNOWN_TERMINAL']+=1
        else:counts[m+'|ROLE_UNKNOWN']+=1
    return valid,dict(counts),direction


# product_current_eurjpy_score.identity sha256:29b166ea41fcda28e82b21f7afdf14655fff9de3435c224545ad0e99109d7009
def identity(z,period,role):
    anchors=tuple(_stamp(x) for x in z.anchor_dates)
    if not anchors or len(set(anchors))!=len(anchors):raise ValueError('PRODUCT_SCORE_ANCHOR')
    return (period,str(z.zone_id),str(z.zone_version),role,anchors,float(z.zone_lower).hex(),float(z.zone_upper).hex())


# product_current_eurjpy_score.digest sha256:d233de57e9c9c6a1858297baca3213c078cd82fa302e91138c303fb8216e310f
def digest(v):return sha256(json.dumps(v,sort_keys=True,separators=(',',':'),default=str,allow_nan=False).encode()).hexdigest()


# product_current_eurjpy_score.summary sha256:186a986120923f46cdbfe3b8f1c7d8eb6d565c8e043224cc37771beac0e0a9d7
def summary(values):
    if not values:return {'count':0,'highest':None,'lowest':None,'mean':None,'median':None,'distribution':{},'at_least70':0,'highest_six_component_bounds':None}
    scores=[v['score_lower']for v in values];bins=Counter()
    for x in scores:
        k='95–100'if x>=95 else'90–<95'if x>=90 else'85–<90'if x>=85 else'80–<85'if x>=80 else'70–<80'if x>=70 else'60–<70'if x>=60 else'50–<60'if x>=50 else'<50';bins[k]+=1
    best=sorted(values,key=lambda a:(-a['score_lower'],a['candidate_id']))[0]
    return {'count':len(scores),'highest':max(scores),'lowest':min(scores),'mean':mean(scores),'median':median(scores),'distribution':dict(bins),
            'at_least70':sum(x>=70 for x in scores),'possible_upper_highest':max(v['score_upper']for v in values),
            'highest_six_component_bounds':{k:{'lower':v['lower'],'upper':v['upper']}for k,v in best['components'].items()},
            'hard_blocked':sum(bool(v['blocked_reasons'])for v in values)}


# g12_early_candidate._finite sha256:c0c0f0b5aaa1b6d2779c0a6628e501140c6fa9a4c5caf62ca2e3c068ebfac27c
def _finite(v):
    return type(v)in(int,float) and isfinite(v)


# g12_early_candidate.proximity sha256:28ff01bfc921741cae3de968cd3b5afb010ad20b7b96538785931de184457d9a
def proximity(*,lower,upper,role,price,low,high,atr,is_yield=False):
    """Original §11.3/§16/structure screen, current touch only, correct side."""
    if (role not in ('support','resistance')or type(is_yield)is not bool
        or not all(_finite(x) and x>0 for x in (lower,upper,price,low,high))
        or lower>upper or low>price or high<price):raise ValueError('G12_PROXIMITY_INPUT')
    # position_C is the original distance/denominator implementation.
    d=position_C(SimpleNamespace(zone_lower=lower,zone_upper=upper),price,atr,is_yield=is_yield)
    over=(price<lower if role=='support'else price>upper)
    touch=low<=upper and high>=lower
    near_pct=d['distance_pct'] is not None and d['distance_pct']<=5
    near_atr=d['distance_atr'] is not None and d['distance_atr']<=3
    status='INVALID_ADVERSE_CLOSE'if over else'OBSERVED_PROXIMITY'if near_pct or near_atr or touch else'OUTSIDE_OR_UNPROVED_PROXIMITY'
    # Distinguish definitively outside from missing ATR in the OR rule.
    known_outside=(d['distance_atr'] is not None and (is_yield or d['distance_pct'] is not None) and not near_pct and not near_atr and not touch and not over)
    return {'status':status,'approach':not over and bool(near_pct or near_atr or touch),
            'known_outside':known_outside,'adverse_close':over,'current_bar_touches':touch,
            'price_zone_relation':'BELOW'if price<lower else'ABOVE'if price>upper else'INSIDE_OR_BOUNDARY',
            'distance':d['distance'],'distance_pct':d['distance_pct'],'distance_atr':d['distance_atr'],
            'percent_pass':near_pct,'atr_pass':near_atr,'price_reference':price}


# pa_candidate_abc.pattern_facts sha256:c8544383dfb8b02d4869e0ac253ad60b8ae188e12d80e9546c21f6c2f1594f08
def pattern_facts(b,start,i,d,pattern,atr,projections):
    if not isfinite(atr) or atr<=0 or start<20 or len(projections)!=i-start+1:return None
    if not ((pattern=='PINBAR' and start==i and pinbar(b.iloc[i],d)) or
            (pattern=='ENGULFING' and start==i-1 and engulfing(b.iloc[start],b.iloc[i],d))):return None
    sig=_combined(b,start,i);F,*_=_pattern_metrics(sig);long=d=='long'
    if not isfinite(F) or F<=0:return None
    bounds=[tuple(map(float,x['bounds'])) for x in projections]
    if any(not all(isfinite(v) and v>0 for v in q) or q[0]>q[1] for q in bounds):return None
    # For dynamic geometry each constituent is compared to the then-known model;
    # static geometry parity is identical to the original combined shape.
    distance=min(_distance(float(b.iloc[k].low),float(b.iloc[k].high),*q) for k,q in zip(range(start,i+1),bounds))
    zlo,zhi=bounds[-1];C=sig['close'];close_distance=_distance(C,C,zlo,zhi)
    if distance>.25*atr or close_distance>5*atr:return None
    pre=b.iloc[start-3:start];closes=list(pre.close)
    arrival=(all(x>y for x,y in zip(closes,closes[1:])) and sig['low']<=pre.low.min()) if long else (all(x<y for x,y in zip(closes,closes[1:])) and sig['high']>=pre.high.max())
    k1=bool(F>=atr and F>=1.5*float((b.iloc[start-20:start].high-b.iloc[start-20:start].low).median()))
    k2=(any(float(b.iloc[k].low)<=q[0]-.3*atr for k,q in zip(range(start,i+1),bounds)) and C>zhi) if long else (any(float(b.iloc[k].high)>=q[1]+.3*atr for k,q in zip(range(start,i+1),bounds)) and C<zlo)
    left=b.iloc[start-1];k3=bool(left.low<=min(sig['open'],C) and max(sig['open'],C)<=left.high and F>left.high-left.low)
    checks=dict(K1=k1,K2=bool(k2),K3=k3,K4=None,K5=None)
    return {'signal':sig,'strict_arrival':bool(arrival),'quality_checks':checks,'technical_stage':'CONFIRMED_LOCAL' if arrival and sum((k1,k2,k3))>=2 else 'GEOMETRY_OBSERVED',
            'distance':float(distance),'close_distance':float(close_distance),'pattern':pattern,'projected_bounds':bounds}


# g3_candidate_v2_ac._basis sha256:2c3c1d6f7b668497b631f93745eafde4b0722a6bac9187f976291ffd49646f67
def _basis(q,scope):
    z=q['zone'];anchors=tuple(_stamp(t)for t in z.anchor_dates)
    if not anchors or len(set(anchors))!=len(anchors) or z.timeframe!=scope.timeframe or q['method'] not in METHODS:
        raise ValueError('G3_AC_BAD_ORIGIN')
    lineage=_digest([scope.instrument_id,scope.source_id,scope.timeframe,q['method'],str(z.zone_id),anchors,q['role_kind']])
    # Same basis + role is consumed once by B; version and geometry explicit
    # for independently observed A continuity (no old-version revival).
    key=(lineage,str(z.zone_version),float(z.zone_lower).hex(),float(z.zone_upper).hex())
    return lineage,key,anchors


# g3_candidate_v2_ac._advance sha256:cd7f3189970578cf64634d8c68b7b19c374ebda2203c8736c148bf587a13ca32
def _advance(active,retired,records):
    """Keep earliest continuous known A, retire disappearing old versions.
    New independently proved versions may be observed; exact retired key
    never resurrects. Same stable A repeated roots never resets its clock.
    """
    retired.update(set(active)-set(records))
    for key in set(active)-set(records):active.pop(key)
    for key,r in records.items():
        if key not in retired and key not in active:active[key]=r
    return active


# g3_candidate_v2_ac._interval_breakout sha256:61960b383c19571923105379bbb3094858a535ed20d24796f151a5f865c414fe
def _interval_breakout(frame,ind,*,left,right,lower,upper,direction,instrument,timeframe,tick):
    """Only bars strictly after observed A through next-root residence."""
    if not 0<=left<=right<len(frame):raise ValueError('G3_AC_INTERVAL_SCOPE')
    d=1 if direction=='long' else -1;bound=upper if d==1 else lower
    for i in range(left+1,right+1):
        atr=ind.atr20_prev.iloc[i]
        if not prior._positive(atr):return None,'B_ATR_UNKNOWN'
        brk,_,_=buffers(instrument,timeframe,tick,float(atr))
        if d*(frame.close.iloc[i]-bound)>=brk:return i,'B_EFFECTIVE_BREAKOUT'
    return None,'B_NOT_OBSERVED'


# g3_candidate_v2._positive sha256:0c03d9e596332e63304130d7585e24ee3da1796979c5642d65d333bffe12d5e1
def _positive(x):
    try:return type(x) is not bool and isfinite(float(x)) and float(x)>0
    except (ValueError,TypeError,OverflowError):return False


# g3_candidate_v2._replay sha256:852fa85d8c9c29be9bef299e4063683e6ed42b33c70908ac5aea4decd09f53b5
def _replay(frame, ind, *, freeze_idx, lower, upper, direction, instrument, timeframe, tick):
    """Original breakout and standard-retest geometry, new candidate timing.
    Private low-level arithmetic; use calculate() for authenticated owner output.
    """
    if direction not in ('long','short') or timeframe not in ('D1','H4') or not 0<lower<=upper:
        raise ValueError('G3_V2_REPLAY_SCOPE')
    d=1 if direction=='long' else -1;boundary=upper if d==1 else lower;opposite=lower if d==1 else upper
    last=len(frame)-1;breakout=first=second=None;stop=None;terminal=None;end=None
    candidate_state='WATCH';structure_state='WAIT_BREAKOUT';body=distance=None
    second_after_expiry=None; separated=False
    for i in range(freeze_idx+1,last+1):
        b=frame.iloc[i];atr=ind.atr20_prev.iloc[i]
        if not _positive(atr):
            return {'status':'UNKNOWN','structure_status':'UNKNOWN_MISSING_ATR','breakout_idx':breakout,
                    'first_idx':first,'second_idx':second,'terminal_idx':None,'age':None,
                    'first_body':body,'first_distance':distance,'stop':None,'second_after_candidate_expiry':None}
        brk,buf,_=buffers(instrument,timeframe,tick,float(atr))
        if breakout is None:
            if d*(b.close-boundary)<brk:continue
            breakout=i;stop=opposite-d*buf;structure_state='WAIT_FIRST_REACTION';continue
        # Protection is frozen from original breakout; no hindsight widening.
        hit=(b.low<=stop if d==1 else b.high>=stop)
        adverse=d*(b.close-opposite)<0
        if hit or adverse:
            structure_state='INVALID_PROTECTION_OR_REVERSE_CLOSE'
            if terminal is None:terminal='INVALID';end=i
            break
        ret=standard_retest_components(b,direction=direction,lower=lower,upper=upper)
        if ret['standard'] is None:
            structure_state='UNKNOWN_BAR';candidate_state='UNKNOWN';break
        if first is None:
            if ret['standard'] is True:
                first=i;candidate_state='ACTIVE';structure_state='FIRST_REACTION_CONFIRMED'
                hist=frame.iloc[max(0,i-10):i]
                if len(hist)==10:body=bool(abs(b.close-b.open)>=float((hist.close-hist.open).abs().median()) and d*(b.close-b.open)>0)
                distance=bool(d*(b.close-boundary)>=.25*float(atr))
            elif i-breakout>=6:
                terminal='EXPIRED';end=i;structure_state='FIRST_REACTION_TIMEOUT';break
            continue
        if second is None:
            if b.low>upper if d==1 else b.high<lower:
                separated=True;structure_state='LEFT_ZONE_AWAIT_SEPARATE_RETEST'
            elif ret['covered'] is True:
                if ret['standard'] is True and separated:
                    second=i;second_after_expiry=i-first>=6
                    structure_state='SECOND_REACTION_OBSERVED_AFTER_SIGNAL_EXPIRY' if second_after_expiry else 'SECOND_REACTION_OBSERVED'
                else:
                    # The contact consumed any prior separation; another
                    # qualifying contact needs a new unambiguous exit.
                    separated=False;structure_state='CONTINUOUS_OR_UNCONFIRMED_SECOND_CONTACT'
        # Sixth completed bar events processed before expiry. Structure
        # observation may continue, but the original signal cannot revive.
        if terminal is None and i-first>=6:
            terminal='EXPIRED';end=i
    if terminal is not None:candidate_state=terminal
    elif first is None:candidate_state='OBSERVE' if breakout is not None else 'WATCH'
    if first is not None and candidate_state=='ACTIVE' and last-first>=6:raise ValueError('G3_V2_EXPIRY_PARITY')
    return {'status':candidate_state,'structure_status':structure_state,'breakout_idx':breakout,'first_idx':first,
            'second_idx':second,'terminal_idx':end,'age':None if first is None else last-first,
            'first_body':body,'first_distance':distance,'stop':stop,'second_after_candidate_expiry':second_after_expiry}


# g3456_candidate_v2_ac_roles._stage sha256:753fe98188fab0538c921d0ca8ace878f97d17a3f4ca4f8225e19e08b6cd7be9
def _stage(state, direction, last):
    """One extant phase; B-to-C conversion replaces the early row."""
    i,k=state['breakout_idx'],state['first_idx']
    if i is None or state['status']=='UNKNOWN':return None
    confirmed='G3' if direction=='long' else 'G4'
    early='G5' if direction=='long' else 'G6'
    if k is None:
        age=last-i
        if state['status'] not in ('OBSERVE','EXPIRED','INVALID') or age<0 or state['status']=='OBSERVE' and age>=6:return None
        return {'strategy':early,'early_strategy':early,'phase':'EARLY_AB','signal_idx':i,'age':age,'technical_stage':'GEOMETRY_OBSERVED','confirm':None,'body':None,'distance':None,'threshold':60}
    if state['age'] is None or not i<k<=last or state['age']!=last-k or state['status']=='ACTIVE' and state['age']>=6:return None
    return {'strategy':confirmed,'early_strategy':early,'phase':'CONFIRMED_ABC','signal_idx':k,'age':state['age'],'technical_stage':'CONFIRMED_LOCAL','confirm':True,'body':state['first_body'],'distance':state['first_distance'],'threshold':70}


# local_owner_compute_kernel._digest sha256:7b8a5ded3245f2a9e056b6b2498fb44d1ed6d9f4213941e3bd4477f3843cdcfe
def _digest(x):
    return sha256(json.dumps(x,separators=(',',':'),allow_nan=False).encode()).hexdigest()


# product_current_g3456_nominal._role_row sha256:ebaa5dd550feec2e3c633001c19763b9129710c99c1087f2c6e156c421cde75f
def _role_row(row,audit,exact,frame):
    z=row['zone']
    if row['method']!='horizontal':return None,'ORIGINAL_CURRENT_ROLE_UNKNOWN'
    if (row['geometry']is not True or row['anchor']is not True or audit is None or audit.state!='MATCH' or audit.expected_status!='VALID'
        or audit.expected_role not in ('support','resistance')):return None,'HORIZONTAL_ROLE_OR_GEOMETRY_UNKNOWN'
    anchors=tuple(int(frame.index.get_loc(t))for t in z.anchor_dates)
    kind=audit.original_kind or z.kind
    candidates=[r for r in exact['horizontal'] if r[0]==kind and tuple(r[3])==anchors]
    if len(candidates)!=1 or tuple(float(x).hex()for x in candidates[0][1:3])!=tuple(float(x).hex()for x in (z.zone_lower,z.zone_upper)):return None,'EXACT_HORIZONTAL_ENDPOINT_UNKNOWN'
    return {**row,'role_valid':True,'role_kind':audit.expected_role},'MODELED_HORIZONTAL_VALID_A'


# product_prefix_geometry_cache._snapshot_exact sha256:8a14e06ed87ed038acc1c68ae122f80814a1e99314e520b7bf693a84c888fcb0
def _snapshot_exact(frame,tf,*,include_usable=False):
    """Same original snapshot, plus the independent oracle already calculated.
    Index only by kind and anchor tuple; retain every duplicate and endpoint.
    """
    ind=old.compute_indicators(frame);pivots=old.production_pivots(frame,tf);raw={}
    usable,reviews=old._automatic_candidates(frame,tf,ind,pivots,{},raw)
    expected,points,exact=old.oracle(frame,tf,include_points=True,include_exact_geometry=True)
    if set(raw)!=set(expected)or set(raw)!=set(old.METHODS):raise ValueError('SEVEN_METHOD_SCOPE')
    ix={t:i for i,t in enumerate(frame.index)};rows=[];stats={};audit_by_zone={}
    for method in old.METHODS:
        matches=defaultdict(list)
        for v in exact[method]:matches[(v[0],tuple(v[3]))].append(v)
        obs=[]
        for z in raw[method]:
            role_audit=old.audit_horizontal_role(frame,z)if method=='horizontal'else None
            if role_audit is not None:audit_by_zone[z]=role_audit
            original=role_audit.original_kind if role_audit and role_audit.original_kind else z.kind
            anchors=tuple(ix[t]for t in z.anchor_dates)
            sig,_=old.independent_geometry_signature(original,z.zone_lower,z.zone_upper,anchors,exact_oracle_rows=matches[(original,anchors)])
            obs.append((z,sig,role_audit))
        source=Counter(expected[method]);own=Counter(x[1]for x in obs)
        method_stats=Counter()
        for z,sig,audit in obs:
            geom=True if source[sig]==own[sig]==1 else None
            anchor=True if geom is True and len(z.anchor_dates)>0 else None
            if audit and audit.state=='MATCH':
                role=bool(audit.expected_status=='VALID') if audit.expected_status in ('VALID','INVALID','EXPIRED') else None
                current_kind=audit.expected_role if audit.expected_role in ('support','resistance')else z.kind
            else:role=None;current_kind=z.kind
            if audit and audit.state=='REJECTED' and 'FAILED_ORIGIN_REACTION'in audit.reasons:role=False
            if current_kind not in ('support','resistance'):current_kind='unknown'
            method_stats['detected']+=1;method_stats['independent_geometry']+=geom is True;method_stats['explicit_invalid']+=role is False
            rows.append({'method':method,'zone':z,'geometry':geom,'anchor':anchor,'role_valid':role,'role_kind':current_kind})
        stats[method]={'detected':method_stats['detected'],'independent_geometry':method_stats['independent_geometry'],'explicit_invalid':method_stats['explicit_invalid'],'detector_oracle_full_multiset_equal':own==source,'oracle_candidates':len(expected[method])}
    calc=old.direction_and_R(frame,pivots,ind)['direction'];direct=old._direction(points)
    verified=direct if (calc,direct)in (('UP','long'),('DOWN','short')) else None
    result=((rows,stats,verified),(expected,points,exact),audit_by_zone)
    return (*result,tuple(usable)) if include_usable else result


# raw_scan._direction sha256:be1cf719a9f4bf94d17dace6b8cb7ed90da690c2b384465fcde23a6bff9b057c
def _direction(points):
    hi=[p[2]for p in points if p[1]=='resistance'];lo=[p[2]for p in points if p[1]=='support']
    if min(len(hi),len(lo))<2:return None
    if hi[-1]>hi[-2]and lo[-1]>lo[-2]:return 'long'
    if hi[-1]<hi[-2]and lo[-1]<lo[-2]:return 'short'
    return None


# raw_scan.snapshot sha256:afc3f3013e7b422a9d6c077f0636f624b1ab2e09b0da6568d2690e0325e98f06
def snapshot(frame,tf):
    ind=compute_indicators(frame);pivots=production_pivots(frame,tf);raw={}
    _,reviews=_automatic_candidates(frame,tf,ind,pivots,{},raw)
    expected,points,exact=oracle(frame,tf,include_points=True,include_exact_geometry=True)
    if set(raw)!=set(expected)or set(raw)!=set(METHODS):raise ValueError('SEVEN_METHOD_SCOPE')
    ix={t:i for i,t in enumerate(frame.index)};rows=[];stats={}
    for method in METHODS:
        obs=[]
        for z in raw[method]:
            role_audit=audit_horizontal_role(frame,z)if method=='horizontal'else None
            original=role_audit.original_kind if role_audit and role_audit.original_kind else z.kind
            anchors=tuple(ix[t]for t in z.anchor_dates)
            sig,_=independent_geometry_signature(original,z.zone_lower,z.zone_upper,anchors,exact_oracle_rows=exact[method])
            obs.append((z,sig,role_audit))
        source=Counter(expected[method]);own=Counter(x[1]for x in obs)
        method_stats=Counter()
        for z,sig,audit in obs:
            # Exact independent match only, duplicates remain unresolved.
            geom=True if source[sig]==own[sig]==1 else None
            anchor=True if geom is True and len(z.anchor_dates)>0 else None
            if audit and audit.state=='MATCH':
                role=bool(audit.expected_status=='VALID') if audit.expected_status in ('VALID','INVALID','EXPIRED') else None
                # VALID only for the current independently audited role.
                current_kind=audit.expected_role if audit.expected_role in ('support','resistance')else z.kind
            else:role=None;current_kind=z.kind
            if audit and audit.state=='REJECTED' and 'FAILED_ORIGIN_REACTION'in audit.reasons:role=False
            if current_kind not in ('support','resistance'):current_kind='unknown'
            method_stats['detected']+=1;method_stats['independent_geometry']+=geom is True;method_stats['explicit_invalid']+=role is False
            rows.append({'method':method,'zone':z,'geometry':geom,'anchor':anchor,'role_valid':role,'role_kind':current_kind})
        stats[method]={'detected':method_stats['detected'],'independent_geometry':method_stats['independent_geometry'],'explicit_invalid':method_stats['explicit_invalid'],'detector_oracle_full_multiset_equal':own==source,'oracle_candidates':len(expected[method])}
    calc=direction_and_R(frame,pivots,ind)['direction'];direct=_direction(points)
    verified=direct if (calc, direct)in (('UP','long'),('DOWN','short')) else None
    return rows,stats,verified


# private_renewed_score._assess_math sha256:b8fa133fdc70d3945df2297b33b8c43384c86b5791e7ce5ed924c1e09cc4d551
def _assess_math(row, *, threshold=LEGACY_THRESHOLD):
    policy=display_policy(threshold)
    _freeze()
    if not isinstance(row,dict) or set(row)!=ALLOWED:raise ValueError('CANDIDATE_INPUT_SCHEMA')
    if row['lane'] not in LANES or row['method']not in CHECKS or row['pool']not in ('global','etf') or row['direction'] not in ('long','short') or row['timeframe']not in ('MN','W1','D1','H4','H1') or row['lifecycle'] not in LIFECYCLE:raise ValueError('CANDIDATE_SCOPE')
    if not all(_nonempty(row[k])for k in ('instrument_id','symbol','candidate_id','snapshot_id','position_label','signal_label')):raise ValueError('IDENTITY')
    if row['lane']=='SYNTHETIC_ONLY':
        if not row['instrument_id'].startswith('SYNTHETIC_') or not row['symbol'].startswith('SYNTHETIC_') or row['source_receipt']!='SYNTHETIC_FIXTURE':raise ValueError('SYNTHETIC_SCOPE')
    else:
        if not isinstance(row['source_receipt'],str)or not re.fullmatch(r'[0-9a-f]{64}',row['source_receipt']):raise ValueError('SOURCE_RECEIPT_MISSING')
    legal,usable=_tri(row['legal_source']),_tri(row['basic_data_usable'])
    for k in ('local_geometry','independent_anchor','current_role','reference_target_valid','reference_protection_valid','attention_same_event'):_tri(row[k])
    checks=row['quality_checks'];directions=row['period_directions']
    if not isinstance(checks,dict) or not isinstance(directions,dict)or set(directions)!=set(PERIODS):raise ValueError('FEATURE_SCOPE')
    aggregate_K13=row['method']=='PA' and set(checks)=={'K13_count','K4','K5'}
    if aggregate_K13:
        if sha256(TRANSPORT.read_bytes()).hexdigest()!=TRANSPORT_SHA or type(checks['K13_count']) is not int or not 0<=checks['K13_count']<=3:raise ValueError('K13_EXACT_COUNT')
        qpoints=[_bound(2*checks['K13_count'],6),_fact(_tri(checks['K4']),2),_fact(_tri(checks['K5']),2)]
    elif set(checks)==set(CHECKS[row['method']]):qpoints=[_fact(_tri(checks[x]),2)for x in CHECKS[row['method']]]
    else:raise ValueError('FEATURE_SCOPE')
    if any(v not in ('long','short','range',None)for v in directions.values()):raise ValueError('DIRECTION_EVIDENCE')
    stage=row['technical_stage'];age=row['age_complete_bars'];rr=row['reference_RR']
    if stage is not None and stage not in STAGES:raise ValueError('STAGE')
    if age is not None and (type(age)is not int or age<0):raise ValueError('AGE')
    if rr is not None:rr=_num(rr,'REFERENCE_RR')
    if row['reference_basis'] not in ('CONDITIONAL_ESTIMATE','VERIFIED_REFERENCE','UNKNOWN'):raise ValueError('RR_BASIS')
    rr_usable=rr is not None and row['reference_target_valid'] is True and row['reference_protection_valid'] is True and row['reference_basis']!='UNKNOWN'
    position=_sum([_fact(row['local_geometry'],15),_fact(row['independent_anchor'],10),_fact(row['current_role'],5)])
    signal=_sum([_bound(STAGES.get(stage),20),*qpoints])
    confluence=_sum([_bound(None if directions[x]is None else 5 if directions[x]==row['direction'] else 2.5 if directions[x]=='range' else 0,5)for x in PERIODS])
    space=_sum([_bound(10*max(0,min(1,rr/2))if rr_usable else None,10)])
    att=row['attention_interval']
    if att is not None:
        if not isinstance(att,(list,tuple))or len(att)!=2:raise ValueError('ATTENTION_INTERVAL')
        lo,hi=map(lambda x:_num(x,'ATTENTION_INTERVAL'),att)
        if not 0<=lo<=hi<=100:raise ValueError('ATTENTION_INTERVAL')
    attention=_sum([(lo/10,hi/10,'CONDITIONAL_INTERVAL'if lo!=hi else'KNOWN')if att is not None and row['attention_same_event']is True else(0.,10.,'UNKNOWN')])
    freshness=_sum([_bound(None if age is None else 5 if age<=1 else 4 if age<=3 else 2 if age<=5 else 0,5)])
    parts=dict(position=position,signal=signal,confluence=confluence,space=space,attention=attention,freshness=freshness)
    low=sum(z['lower']for z in parts.values());high=sum(z['upper']for z in parts.values())
    assert 0<=low<=high<=100+1e-9
    reasons=[]
    if legal is not True or usable is not True:reasons.append('DATA_OR_PERMISSION_UNESTABLISHED')
    if row['lifecycle']in TERMINAL or (age is not None and age>=6):reasons.append('KNOWN_TERMINAL_OR_OUTSIDE_NATIVE_WINDOW')
    if row['current_role']is False or row['local_geometry']is False:reasons.append('KNOWN_CURRENT_LOCATION_INVALID')
    if stage=='NO_LOCAL_SIGNAL':reasons.append('KNOWN_NO_LOCAL_SIGNAL')
    # No actual order/execution gate, quote, net RR, parent, formal score or M5 involved.
    if rr_usable:
        rr_status='REFERENCE_BELOW_1'if rr<1 else 'REFERENCE_BELOW_1_5'if rr<1.5 else'REFERENCE_AT_LEAST_1_5'
    else:rr_status='UNKNOWN_REFERENCE_NOT_ESTABLISHED'
    if row['lifecycle']=='UNKNOWN':risk=['UNKNOWN_LIFECYCLE']
    else:risk=[]
    if not rr_usable or rr<1.5:risk.append(rr_status)
    if rr_usable and row['reference_basis']=='CONDITIONAL_ESTIMATE':risk.append('CONDITIONAL_RR_NOT_ACTUAL_EXECUTION')
    if row['lane']=='SYNTHETIC_ONLY':risk.append('SYNTHETIC_ONLY_NOT_REAL_MARKET')
    else:risk.append('PRIVATE_HISTORICAL_NOMINAL_CLOCK_NOT_ACTUAL_0830')
    return {'schema':'SIMPLIFIED-CANDIDATE-0.1','frozen_sha':FROZEN_SHA,**{k:row[k]for k in ('lane','pool','instrument_id','symbol','candidate_id','snapshot_id','timeframe','method','direction','position_label','signal_label')},'score_lower':round(low,10),'score_upper':round(high,10),'display_eligible':not reasons and low>=threshold,'label':_grade(low,threshold),'components':parts,'blocked_reasons':reasons,'reference_RR':rr if rr_usable else None,'reference_RR_status':rr_status,'risk':risk,'formal_trade_eligible':None,'M5':'LOCKED','actual_order':False,**policy,**(evidence_metadata(parts,low,high)if policy else {})}


# event_attention._interval sha256:7b820be6448cc47bfb4022988f0464b1418d1563ea4bcbe5b7bb90a13450e8d8
def _interval(values,weights):
    lo=hi=0.
    for v,w in zip(values,weights):
        if v is None:a,b=0.,100.
        elif isinstance(v,(tuple,list)):
            a,b=map(float,v)
        else:a=b=float(v)
        if not all(math.isfinite(x) for x in (a,b)) or not 0<=a<=b<=100:raise ValueError("BAD_COMPONENT")
        lo+=w*a;hi+=w*b
    return [min(100.,lo),min(100.,hi)]


# event_space._nearest sha256:d19120644c8c6be8633d3e4c3b4f91458c07cf9e10094d2c01e5e963be12940e
def _nearest(rows,*,direction,entry,atr,excluded):
    """Select a uniquely proven local barrier only, never pass unknown nearer rows."""
    expected="resistance" if direction=="long" else "support"
    opposite="support" if direction=="long" else "resistance"
    certain=[];uncertain=[]
    for r in rows:
        if r["id"]==excluded:continue
        lo,hi=r["lower"],r["upper"]
        if r["geometry"] is not True:
            # Unmatched coordinates cannot establish exclusion.
            uncertain.append(0.);continue
        if r["valid"] is False or (r["valid"] is True and r["role"]==opposite):
            continue
        if direction=="long":
            if hi<entry:continue
            dist=max(0.,lo-entry)
        else:
            if lo>entry:continue
            dist=max(0.,entry-hi)
        if dist>4*atr:continue
        if r["valid"] is True and r["role"]==expected:certain.append((dist,r))
        else:uncertain.append(dist)
    if not certain:return None,"UNKNOWN_NEARER_OR_NO_LOCAL_BARRIER" if uncertain else "AUDITED_NO_LOCAL_BARRIER_WITHIN_4ATR"
    distance=min(x[0] for x in certain)
    closest=[r for d,r in certain if d==distance]
    if distance==0:return None,"OVERLAPPING_LOCAL_OBSTACLE"
    if any(v<=distance for v in uncertain):return None,"NEARER_OR_EQUAL_LOCAL_BARRIER_UNRESOLVED"
    if len(closest)!=1:return None,"TIED_LOCAL_BARRIER_UNRESOLVED"
    return closest[0],"LOCAL_UNIQUE_FIRST_BARRIER"


# candidate_dynamic_A_replay.replay sha256:cfea76b3f3d26aee341493838aa2d57292732c889aff09fa06d3d04df325116b
def replay(frame,ind,*,freeze_idx,direction,instrument,timeframe,tick,projection):
    d=1 if direction=='long'else-1;last=len(frame)-1
    breakout=first=second=stop=terminal=end=None;candidate='WATCH';structure='WAIT_BREAKOUT';body=distance=None;late=None;separated=False
    if direction not in ('long','short')or timeframe not in ('H4','D1'):raise ValueError('DYNAMIC_REPLAY_SCOPE')
    def unknown(reason):return {'status':'UNKNOWN','structure_status':reason,'breakout_idx':breakout,'first_idx':first,'second_idx':second,'terminal_idx':end,
        'age':None,'first_body':body,'first_distance':distance,'stop':None,'second_after_candidate_expiry':None}
    for i in range(freeze_idx+1,last+1):
        b=frame.iloc[i];atr=ind.atr20_prev.iloc[i]
        if not prior._positive(atr):return unknown('UNKNOWN_MISSING_ATR')
        try:lo,hi=projection(i)['bounds']
        except (ValueError,TypeError,KeyError,IndexError,AttributeError):return unknown('UNKNOWN_DYNAMIC_PROJECTION')
        brk,buf,_=buffers(instrument,timeframe,tick,float(atr));boundary=hi if d==1 else lo;opposite=lo if d==1 else hi
        if breakout is None:
            if d*(b.close-boundary)<brk:continue
            breakout=i;stop=opposite-d*buf;structure='WAIT_FIRST_REACTION';continue
        # The protected price is fixed at B; a moving boundary does not
        # retrospectively move it. Reverse close tests current known projection.
        if (b.low<=stop if d==1 else b.high>=stop)or d*(b.close-opposite)<0:
            structure='INVALID_PROTECTION_OR_REVERSE_CLOSE'
            if terminal is None:terminal='INVALID';end=i
            break
        ret=standard_retest_components(b,direction=direction,lower=lo,upper=hi)
        if ret['standard'] is None:return unknown('UNKNOWN_DYNAMIC_BAR')
        if first is None:
            if ret['standard'] is True:
                first=i;candidate='ACTIVE';structure='FIRST_REACTION_CONFIRMED';hist=frame.iloc[max(0,i-10):i]
                if len(hist)==10:body=bool(abs(b.close-b.open)>=float((hist.close-hist.open).abs().median())and d*(b.close-b.open)>0)
                distance=bool(d*(b.close-boundary)>=.25*float(atr))
            elif i-breakout>=6:terminal='EXPIRED';end=i;structure='FIRST_REACTION_TIMEOUT';break
            continue
        if second is None:
            if b.low>hi if d==1 else b.high<lo:separated=True;structure='LEFT_ZONE_AWAIT_SEPARATE_RETEST'
            elif ret['covered'] is True:
                if ret['standard']is True and separated:
                    second=i;late=i-first>=6;structure='SECOND_REACTION_OBSERVED_AFTER_SIGNAL_EXPIRY'if late else'SECOND_REACTION_OBSERVED'
                else:separated=False;structure='CONTINUOUS_OR_UNCONFIRMED_SECOND_CONTACT'
        if terminal is None and i-first>=6:terminal='EXPIRED';end=i
    if terminal is not None:candidate=terminal
    elif first is None:candidate='OBSERVE'if breakout is not None else'WATCH'
    return {'status':candidate,'structure_status':structure,'breakout_idx':breakout,'first_idx':first,'second_idx':second,'terminal_idx':end,
            'age':None if first is None else last-first,'first_body':body,'first_distance':distance,'stop':stop,'second_after_candidate_expiry':late}


# candidate_dynamic_A_replay.interval_breakout sha256:cf418002cb97a5413712b564401a626d1f173f2413fcaabab2ad1084bd618143
def interval_breakout(frame,ind,*,left,right,direction,instrument,timeframe,tick,projection):
    if not 0<=left<=right<len(frame):raise ValueError('DYNAMIC_INTERVAL_SCOPE')
    d=1 if direction=='long'else-1
    for i in range(left+1,right+1):
        atr=ind.atr20_prev.iloc[i]
        if not prior._positive(atr):return None,'B_ATR_UNKNOWN'
        try:lo,hi=projection(i)['bounds']
        except(ValueError,KeyError,TypeError,IndexError,AttributeError):return None,'B_DYNAMIC_PROJECTION_UNKNOWN'
        brk,_,_=buffers(instrument,timeframe,tick,float(atr))
        if d*(frame.close.iloc[i]-(hi if d==1 else lo))>=brk:return i,'B_EFFECTIVE_BREAKOUT'
    return None,'B_NOT_OBSERVED'


# ../production/structure/attention_audit._c sha256:326d46f8e121c92ddee6dec72dec7cbdc60f3282cabed5f4ca859d5c6fcf9ca0
def _c(distance,atr):
    if distance is None or atr is None or not math.isfinite(atr) or atr<=0:return None
    z=distance/atr
    return 100 if z<=.5 else 85 if z<=1 else 70 if z<=2 else 55 if z<=3 else 35 if z<=5 else 15


# ../production/structure/attention_audit._partial_R sha256:ff85275f18dcbc37a4ba1c1492a033f89f5b3ffb1e955e2b3eb3f3f6cc0a4ba9
def _partial_R(frame,points,atr):
    """Ch14.2/14.3 independently calculated; no inferred Ch14.4 impulse."""
    highs=[p[2] for p in points if p[1]=="resistance"][-3:]
    lows=[p[2] for p in points if p[1]=="support"][-3:]
    U=D=structure=direction=slope_score=None
    if len(highs)==len(lows)==3:
        deltas=[b-a for z in (highs,lows) for a,b in zip(z,z[1:])]
        U=sum(v>0 for v in deltas)*25;D=sum(v<0 for v in deltas)*25
        structure=max(U,D)
        direction="UP" if U>=75 and U>D else "DOWN" if D>=75 and D>U else "UNCLEAR"
    if len(frame)>=20 and atr is not None and math.isfinite(atr) and atr>0:
        closes=tuple(map(float,frame.close.iloc[-20:]))
        mean=math.fsum(closes)/20
        slope=math.fsum((i-9.5)*(v-mean) for i,v in enumerate(closes))/math.fsum((i-9.5)**2 for i in range(20))
        k=abs(slope)*20/atr
        slope_score=100 if k>=2 else 85 if k>=1.5 else 70 if k>=1 else 50 if k>=.5 else 30 if k>=.25 else 15
    return {"U":U,"D":D,"structure_direction":direction,"R_structure":structure,"R_slope":slope_score,
            "R_retracement":None,"R":None,"retracement_status":"CONFIRMED_IMPULSE_AND_RETRACEMENT_NOT_INDEPENDENTLY_PROVED"}


# ../production/structure/attention_audit._T_quality_scalars sha256:3ab82d563cda5dd180983bbea57dbde2040c3491afbb2f79368c492aa2b18fd4
def _T_quality_scalars(count,maximum,bars,methods):
    """Original §15.1 scalar arithmetic, after independent source proofs.

    This is deliberately not a source/role/age authority. A methods set
    containing a Fibonacci adjunct is not credited automatically.
    """
    if (type(count) is not int or count<1 or type(bars) is not int or bars<0
        or not math.isfinite(float(maximum)) or maximum<0):
        raise ValueError("SCORE_T_SCALAR_INPUT_INVALID")
    names=set(methods)
    out={"test_count":40 if count==1 else 70 if count==2 else 90 if count==3 else 100,
         "reaction":30 if maximum<.5 else 60 if maximum<1 else 80 if maximum<1.5 else 100,
         "freshness":100 if bars<=5 else 80 if bars<=10 else 60 if bars<=20 else 40,
         "methods":None}
    if names and "fibonacci" not in names:
        n=len(names);out["methods"]=40 if n==1 else 70 if n==2 else 100
    return out


# Exact namespace adapters for two extracted function bodies. No old module
# is imported; attributes refer only to the functions/primitives above.
old=SimpleNamespace(compute_indicators=compute_indicators,production_pivots=production_pivots,
    _automatic_candidates=_automatic_candidates,oracle=oracle,METHODS=METHODS,
    audit_horizontal_role=audit_horizontal_role,independent_geometry_signature=independent_geometry_signature,
    direction_and_R=direction_and_R,_direction=_direction)
prior=SimpleNamespace(_positive=_positive)
