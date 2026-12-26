"""Current nominal-owner Fibonacci eligible-context geometry diagnostic.

Exact cached independent oracle and original horizontal role audits; no
synthetic relabel, no new provider read. The oracle intentionally includes
levels near inactive geometry; detector requires an active horizontal parent.
Only an absent level with all exact matching terminal-inactive parents may be
classified context-ineligible. Present projections remain UNKNOWN auxiliaries.
"""
from collections import Counter
from math import fsum,isfinite
import pandas as pd
from .hybrid_math import _stamp
from .hybrid_fib_context_math import classify,disposition
from src.production.structure import production_pivots
from src.production.structure.reviewer import independent_geometry_signature
from src.indicators import compute_indicators

def _key(k,lo,hi,anchors):return k,float(lo).hex(),float(hi).hex(),tuple(anchors)
def _dist(lo,hi,v):return max(0.,lo-v,v-hi)

def audit(cache,root_bundle):
    from .hybrid_current_kernel import _frame_digest
    f=cache.frame;s=cache.scope;n=len(f)
    if not (str(s.instrument_id).startswith("SYNTHETIC_") and str(s.source_id).startswith("SYNTHETIC_")):
        raise ValueError("PUBLIC_FIB_SYNTHETIC_ONLY")
    out={'scope':'CURRENT_D1_NOMINAL_OWNER_FIB_CONTEXT_ONLY','status':'CONTEXT_UNPROVED',
         'legacy_geometry_complete':None,'eligible_context_geometry_complete':False,
         'candidate_only':True,'formal':None,'score_authority':False,'M5':'LOCKED',
         'present_auxiliary_role_unknown_count':0,'proved_context_ineligible_absent_count':0,
         'missing_expected_count':None,'classification_counts':{},'clock_basis':'NOMINAL_COMPLETE_SOURCE_CURRENT_CAPTURE_NOT_ACTUAL_HISTORICAL_KNOWN'}
    if s.timeframe!='D1':return {**out,'status':'D1_CONTEXT_ONLY_OTHER_PERIOD_NOT_RUN'}
    labels,h=_frame_digest(f)
    if h!=s.frame_digest or len(f)!=250 or any(b-a!=pd.Timedelta(days=1)for a,b in zip(f.index,f.index[1:]))or _stamp(f.index[-1]+pd.Timedelta(days=1))>_stamp(s.captured_at):
        return {**out,'status':'SOURCE_PREFIX_OR_COMPLETE_BAR_CLOCK_UNPROVED'}
    root,oracle,audits=root_bundle;raw,stats,_=root;expected,points,exact=oracle
    out['legacy_geometry_complete']=stats['fibonacci']['detector_oracle_full_multiset_equal']is True
    if out['legacy_geometry_complete']:return {**out,'status':'LEGACY_GEOMETRY_ALREADY_COMPLETE','eligible_context_geometry_complete':True,'present_auxiliary_role_unknown_count':stats['fibonacci']['detected']}
    # Verify wave identity, anchor values and confirmation clocks against the
    # already independently derived pivot sequence at this same prefix.
    det=production_pivots(f,'D1')
    if len(points)<2 or len(det)<2:return {**out,'status':'LAST_WAVE_UNPROVED'}
    p,q=points[-2:];u,v=det[-2:]
    if tuple((x.anchor_idx,x.kind,float(x.price).hex(),x.confirmed_idx)for x in (u,v))!=tuple((x[0],x[1],float(x[2]).hex(),x[3])for x in (p,q)) or p[1]==q[1] or not 0<=p[0]<q[0]<n or max(p[3],q[3])>=n:
        return {**out,'status':'INDEPENDENT_LAST_WAVE_OR_CAUSAL_CONFIRMATION_MISMATCH'}
    hrows={};fib=[]
    for r in raw:
        m=r['method'];z=r['zone']
        if m not in ('horizontal','fibonacci'):continue
        if r['geometry']is not True or r['anchor']is not True:return {**out,'status':'EXACT_PARENT_OR_PRESENT_FIB_GEOMETRY_UNKNOWN'}
        anchors=tuple(int(f.index.get_loc(t))for t in z.anchor_dates);a=audits.get(z)if m=='horizontal'else None
        k=_key(a.original_kind if a and a.original_kind else z.kind,z.zone_lower,z.zone_upper,anchors)
        if m=='horizontal':
            original=a.original_kind if a and a.original_kind else z.kind
            k,_=independent_geometry_signature(original,z.zone_lower,z.zone_upper,anchors,exact_oracle_rows=exact['horizontal'])
            if k in hrows:return {**out,'status':'DUPLICATE_PARENT_GEOMETRY'}
            hrows[k]=(z,a)
        else:
            if anchors!=(p[0],q[0])or z.confirmed_idx!=max(p[3],q[3]):return {**out,'status':'PRESENT_FIB_ANCHOR_OR_AVAILABILITY_MISMATCH'}
            fib.append(k)
    independent_h={(x[0],round(float(x[1]),10),round(float(x[2]),10),tuple(x[3])):(x[1],x[2])for x in exact['horizontal']}
    if len(independent_h)!=len(exact['horizontal'])or set(hrows)!=set(independent_h)or stats['horizontal']['detector_oracle_full_multiset_equal']is not True:
        return {**out,'status':'INDEPENDENT_HORIZONTAL_EXACT_PARENT_UNIVERSE_MISMATCH'}
    obs=Counter(fib);potential=Counter(_key(*x)for x in exact['fibonacci'])
    if any(v!=1 for v in obs.values())or any(v!=1 for v in potential.values())or obs-potential:return {**out,'status':'PRESENT_FIB_DUPLICATE_OR_UNEXPECTED_GEOMETRY'}
    out.update(present_auxiliary_role_unknown_count=len(fib),missing_expected_count=sum((potential-obs).values()))
    # Independent scalar ATR and original production ATR; if near membership
    # differs at precision boundary, fail closed rather than waive a level.
    highs=list(map(float,f.high));lows=list(map(float,f.low));closes=list(map(float,f.close))
    tr=[highs[0]-lows[0]]+[max(highs[i]-lows[i],abs(highs[i]-closes[i-1]),abs(lows[i]-closes[i-1]))for i in range(1,n)]
    ia=fsum(tr[-20:])/20;da=float(compute_indicators(f).atr20.iloc[-1])
    if not all(isfinite(x)and x>0 for x in (ia,da)):return {**out,'status':'CURRENT_ATR_UNPROVED'}
    states=Counter();reconstructed=[]
    for ratio in (.382,.5,.618,.786):
        value=q[2]+(p[2]-q[2])*ratio;k=_key('unknown',value,value,(p[0],q[0]))
        near_i={x for x,(l,u)in independent_h.items()if _dist(l,u,value)<=.25*ia}
        near_d={x for x,(z,_)in hrows.items()if _dist(float(z.zone_lower),float(z.zone_upper),value)<=.25*da}
        if near_i!=near_d:return {**out,'status':'PARENT_NEARNESS_PRECISION_MEMBERSHIP_MISMATCH'}
        if not near_i:
            if obs[k]or potential[k]:return {**out,'status':'UNEXPECTED_PROJECTION_WITHOUT_PARENT'}
            states['NO_GEOMETRIC_PARENT_FOR_RATIO']+=1;continue
        reconstructed.append(k);ps=[]
        for x in near_i:
            z,a=hrows[x]
            ps.append(classify({'active':bool(z.active),'audit_state':a.state if a is not None else None,'detector_role_status':z.role_status,'expected_status':a.expected_status if a is not None else None}))
        state=disposition(ps,obs[k]==1,True)
        states[state]+=1
    out['classification_counts']=dict(states)
    if Counter(reconstructed)!=potential:return {**out,'status':'INDEPENDENT_WAVE_PROJECTION_UNIVERSE_MISMATCH'}
    n_abs=states['PROVED_CONTEXT_INELIGIBLE']
    out['proved_context_ineligible_absent_count']=n_abs
    if n_abs!=out['missing_expected_count']or n_abs==0 or any(k.startswith('BLOCK_')for k in states) or states['PRESENT_SUPPORTED']!=len(fib):
        return {**out,'status':'UNRESOLVED_PARENT_ROLE_OR_MISSING_ACTIVE_PROJECTION'}
    return {**out,'status':'PROVED_ABSENT_FIB_CONTEXT_INELIGIBLE_ONLY','eligible_context_geometry_complete':True}
