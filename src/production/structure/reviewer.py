"""Independent raw OHLC audit, not a source license or formal snapshot signer.

Geometry enumeration deliberately does not call detector pivot, ATR, reaction,
horizontal, auxiliary or clustering helpers. A successful comparison proves
the implemented candidate geometry only. Independent role/fusion/freeze,
mechanical adjustment and obstacle completeness remain separately gated.
"""
from dataclasses import dataclass,asdict,replace
from itertools import combinations
from collections import Counter
from numbers import Integral,Real
from hashlib import sha256
import json,math
import pandas as pd
from .calculation import METHODS
from .automatic import calculate_automatic_structure
from .role_audit import audit_horizontal_role,audit_dynamic_role
from . import Reaction
from .period_scope import review_periods,detector_scope_matches,ETF

TF=("MN","W1","D1","H4")
def digest(x):return sha256(json.dumps(x,sort_keys=True,separators=(",",":"),default=str,allow_nan=False).encode()).hexdigest()
def stamp(x):
    t=pd.Timestamp(x)
    if t.tzinfo is None:raise ValueError("naive timestamp")
    return t.tz_convert("UTC")
def _nominal_h4_fast_rows(f):
    """Narrow mixed-dtype rows produced by current nominal H4 adapter only.

    No publication or revision columns. Other source schemas retain the
    original Series traversal (including its type checks).
    """
    return (f.columns.is_unique
            and set(f.columns)=={"open","high","low","close","is_closed","bar_start","bar_end","instrument_id","source_id","timeframe"}
            and all(str(f[k].dtype)=="float64" for k in ("open","high","low","close"))
            and str(f.is_closed.dtype)=="bool"
            and f.timeframe.eq("H4").all())

def prefix(f,cut,instrument,*,availability_cutoff=None):
    """Exact completed market prefix, optionally with an observed-data clock.

    Legacy/synthetic mode keeps its original close-clock contract. Explicit
    mode does not silently drop unavailable rows or invent publication/revision
    times: that would change the raw geometry and conceal missing evidence.
    The decision cutoff is separate from nominal bar dates.
    """
    cut=stamp(cut)
    deadline=stamp(availability_cutoff) if availability_cutoff is not None else None
    if deadline is not None and deadline<cut:raise ValueError("AVAILABILITY_BEFORE_MARKET_CUTOFF")
    if not isinstance(f,pd.DataFrame) or not isinstance(f.index,pd.DatetimeIndex) or f.index.tz is None or not f.index.is_unique or not f.index.is_monotonic_increasing:
        raise ValueError("invalid chronology or duplicate bar")
    f=f.loc[f.index<=cut]
    if not len(f) or not all(c in f for c in ("instrument_id","open","high","low","close","is_closed")) or not f.instrument_id.eq(instrument).all():
        raise ValueError("missing or cross-asset identity")
    if "source_id" in f and (f.source_id.isna().any() or f.source_id.nunique()!=1):raise ValueError("mixed or missing source identity")
    if deadline is not None:
        required={"source_id","timeframe","bar_start","bar_end","published_at","revision","retrieved_at"}
        if not required.issubset(f.columns):raise ValueError("EXPLICIT_AVAILABILITY_PROVENANCE_MISSING")
        unknown={"","UNKNOWN","UNVERIFIED","NONE","NULL","N/A","NA"}
        if (not isinstance(instrument,str) or instrument.strip().upper() in unknown
            or not all(isinstance(v,str) and v.strip().upper() not in unknown for v in f.source_id)
            or not all(isinstance(v,str) and v in TF for v in f.timeframe) or f.timeframe.nunique()!=1):
            raise ValueError("EXPLICIT_AVAILABILITY_SOURCE_OR_PERIOD_UNKNOWN")
    if deadline is None and _nominal_h4_fast_rows(f):
        # Same scalar float and closed-status checks; no vintage columns
        # exist in this narrowly scoped synthetic/current nominal frame.
        for o,h,l,close,closed in f[["open","high","low","close","is_closed"]].itertuples(index=False,name=None):
            a,b,c,d=map(float,(o,h,l,close))
            if not all(math.isfinite(v) and v>0 for v in (a,b,c,d)) or not c<=min(a,d)<=max(a,d)<=b or closed not in (True,1):
                raise ValueError("invalid OHLC/closed status")
        return f
    previous=None
    for i,r in f.iterrows():
        a,b,c,d=map(float,(r.open,r.high,r.low,r.close))
        if not all(math.isfinite(v) and v>0 for v in (a,b,c,d)) or not c<=min(a,d)<=max(a,d)<=b or r.is_closed not in (True,1):
            raise ValueError("invalid OHLC/closed status")
        if deadline is None:
            if "published_at" in f and stamp(r.published_at)>stamp(i):raise ValueError("future publication")
            continue
        # Exact raw bar revision at the selected source-vintage cutoff.
        # Missing revision publication can be inferred only for explicit
        # revision zero, when the original publication is authoritative.
        start,end=stamp(r.bar_start),stamp(r.bar_end)
        pub,ret=stamp(r.published_at),stamp(r.retrieved_at)
        revision=r.revision
        if isinstance(revision,bool) or not isinstance(revision,Integral) or revision<0:
            raise ValueError("EXPLICIT_REVISION_ID_UNKNOWN")
        if "revision_published_at" in f:rev=stamp(r.revision_published_at)
        elif revision==0:rev=pub
        else:raise ValueError("EXPLICIT_REVISION_PUBLICATION_UNKNOWN")
        if (start>=end or end!=stamp(i) or (previous is not None and previous>start)
                or not end<=pub<=rev<=ret<=deadline):
            raise ValueError("EXPLICIT_RAW_AVAILABILITY_OR_BAR_CLOCK_INVALID")
        previous=end
    return f

def independent_geometry_signature(kind,lo,hi,anchors,*,exact_oracle_rows=()):
    """Repair round dispatch only after exact independent binary endpoint proof.

    Existing ten-decimal comparison and all candidate/role/causal gates are
    unchanged. NumPy scalars can round differently than Python float for the
    same represented binary value. Never normalize a nearby different value,
    an ambiguous identity, or an endpoint whose conversion loses precision.
    """
    anchors=tuple(anchors)
    legacy=(kind,round(lo,10),round(hi,10),anchors)
    try:
        if any(isinstance(v,bool) or not isinstance(v,Real) for v in (lo,hi)):return legacy,None
        values=tuple(float(v) for v in (lo,hi))
        if not all(math.isfinite(v) for v in values):return legacy,None
        if any(v.as_integer_ratio()!=x.as_integer_ratio() for v,x in zip((lo,hi),values)):return legacy,None
        canonical=(kind,round(values[0],10),round(values[1],10),anchors)
        if canonical==legacy:return legacy,None
        matched=[r for r in exact_oracle_rows if r[0]==kind and tuple(r[3])==anchors]
        if len(matched)!=1:return legacy,None
        expected=matched[0]
        # hex binds exact binary representation, including sign of zero.
        if tuple(x.hex() for x in values)!=tuple(float(x).hex() for x in expected[1:3]):return legacy,None
        witness={"status":"ROUND_DISPATCH_ONLY_EXACT_BINARY_ENDPOINTS","exact_binary_endpoints":True,
                 "independent_original_role_anchor_identity_count":1,"original_precision_decimals":10,
                 "exact_endpoint_proof_sha256":digest([kind,anchors,tuple(x.hex() for x in values)])}
        return canonical,{**witness,"witness_sha256":digest(witness)}
    except (ValueError,TypeError,AttributeError,OverflowError):return legacy,None


def oracle(f,tf,*,include_points=False,include_exact_geometry=False):
    n=len(f);H=list(map(float,f.high));L=list(map(float,f.low));C=list(map(float,f.close))
    tr=[H[0]-L[0]]+[max(H[i]-L[i],abs(H[i]-C[i-1]),abs(L[i]-C[i-1])) for i in range(1,n)]
    atr=[None]*19+[math.fsum(tr[i-19:i+1])/20 for i in range(19,n)] if n>=20 else [None]*n
    prior=[None]+atr[:-1];k=1 if tf=="MN" else 2;points=[]
    for kind,series in (("support",L),("resistance",H)):
        seq=[]
        for i in range(k,n-k):
            v=series[i];start=i
            while start>0 and series[start-1]==v:start-=1
            if start<k:continue
            adjacent=series[start-k:start]+series[i+1:i+k+1]
            if not (all(v<x for x in adjacent) if kind=="support" else all(v>x for x in adjacent)):continue
            if seq and i-seq[-1][0]<3:
                if not (v<seq[-1][2] if kind=="support" else v>seq[-1][2]):continue
                seq.pop()
            seq.append((i,kind,v,i+k))
        points+=seq
    points.sort()
    def reaction(p):
        i,kind,v,confirmed=p;a=prior[i]
        if a is None or a<=0:return "UNKNOWN",None
        for j in range(i+1,min(i+6,n)):
            if (H[j]-v if kind=="support" else v-L[j])>=.5*a:
                return "CONFIRMED",max(confirmed,j)
        return ("FAILED" if i+5<n else "TESTING"),None
    if include_exact_geometry and not include_points:raise ValueError("EXACT_GEOMETRY_REQUIRES_SOURCE_POINTS")
    stores={m:[] for m in METHODS};exact_stores={m:[] for m in METHODS} if include_exact_geometry else None
    def result():return (stores,points,exact_stores) if include_exact_geometry else (stores,points) if include_points else stores
    # Signatures retain distinct geometries for same anchor dates. Round
    # comparison only to 10 decimal places to absorb summation order error.
    def emit(m,kind,lo,hi,indices):
        stores[m].append((kind,round(lo,10),round(hi,10),tuple(indices)))
        if exact_stores is not None:exact_stores[m].append((kind,float(lo),float(hi),tuple(indices)))
    if n<20 or not atr[-1]:return result()
    a=atr[-1];last=n-1
    for kind in ("support","resistance"):
        seq=[p for p in points if p[1]==kind]
        for group in list(combinations(seq,2))+([(p,) for p in seq] if tf in ("MN","W1") else []):
            if len(group)==2 and group[1][0]-group[0][0]<5:continue
            if any(reaction(p)[0]=="FAILED" for p in group):continue
            ca=atr[max(p[3] for p in group)]
            if not ca or max(p[2] for p in group)-min(p[2] for p in group)>.5*ca:continue
            emit("horizontal",kind,min(p[2] for p in group)-.1*ca,max(p[2] for p in group)+.1*ca,[p[0] for p in group])
    bins=[math.floor(c/(.25*a)) for c in C[-20:]]
    for b in sorted(set(bins)):
        indices=[j for j,x in enumerate(bins) if b<=x<=b+3]
        occupied=sorted({bins[j] for j in indices})
        if len(indices)>=6 and occupied==list(range(occupied[0],occupied[-1]+1)):
            emit("density","unknown",occupied[0]*.25*a,(occupied[-1]+1)*.25*a,[n-20+j for j in indices])
    # Identify maximal equal-direction close runs, first qualifying prefix.
    start=0
    while start<n-1:
        d=(C[start+1]>C[start])-(C[start+1]<C[start]);end=start+1
        while end<n-1 and ((C[end+1]>C[end])-(C[end+1]<C[end]))==d:end+=1
        base=prior[start+1]
        if d and base and any(abs(C[j]-C[start])>=1.5*base for j in range(start+3,end+1)):
            emit("impulse_origin","support" if d>0 else "resistance",L[start],H[start],(start,))
        start=end
    for kind in ("support","resistance"):
        seq=[p for p in points if p[1]==kind]
        for u,v,w in zip(seq,seq[1:],seq[2:]):
            slope=(v[2]-u[2])/(v[0]-u[0])
            line=lambda i:u[2]+slope*(i-u[0])
            if not prior[w[0]] or reaction(w)[0]!="CONFIRMED" or abs(w[2]-line(w[0]))>.25*prior[w[0]]:continue
            emit("trendline",kind,line(last),line(last),(u[0],v[0],w[0]))
            opp=[]
            for p in points:
                if p[1]==kind or p[0]<=u[0] or not prior[p[0]] or reaction(p)[0]!="CONFIRMED":continue
                offset=p[2]-line(p[0])
                if (kind=="support" and offset>0) or (kind=="resistance" and offset<0):opp.append((p,offset))
            for (p,x),(q,y) in zip(opp,opp[1:]):
                if abs(x-y)<=.25*min(prior[p[0]],prior[q[0]]):
                    value=line(last)+(x+y)/2
                    emit("channel","resistance" if kind=="support" else "support",value,value,(u[0],v[0],w[0],p[0],q[0]));break
    for j in range(1,n):
        if not prior[j]:continue
        if L[j]-H[j-1]>=.5*prior[j]:emit("gap","support",H[j-1],L[j],(j-1,j))
        elif L[j-1]-H[j]>=.5*prior[j]:emit("gap","resistance",H[j],L[j-1],(j-1,j))
    # Fibonacci requires external verified active structure, not raw pivot
    # geometry alone. Enumerate possible levels; filter only after role audit.
    if len(points)>=2:
        p,q=points[-2:]
        if p[1]!=q[1]:
            for ratio in (.382,.5,.618,.786):
                value=q[2]+(p[2]-q[2])*ratio
                if any(max(0.,lo-value,value-hi)<=.25*a for _,lo,hi,_ in stores["horizontal"]):
                    emit("fibonacci","unknown",value,value,(p[0],q[0]))
    return result()


def _tr_atr(f):
    h=list(map(float,f.high));l=list(map(float,f.low));c=list(map(float,f.close))
    tr=[h[0]-l[0]]+[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,len(h))]
    return h,l,c,[None]*19+[math.fsum(tr[i-19:i+1])/20 for i in range(19,len(h))] if len(h)>=20 else [None]*len(h)

def _independent_toy_episode_context(f,fin):
    """Independent scalar-audit gate for the explicit continuous toy source."""
    for x in (f,fin):
        if x.empty or not {"instrument_id","source_id","published_at","is_closed"}.issubset(x.columns):return False
        if set(x.instrument_id)!={"SYNTHETIC_RAW_SCENARIO"} or set(x.source_id)!={"SYNTHETIC_CONTINUOUS_4H"} or not x.is_closed.isin([True,1]).all():return False
        ix=x.index
        if not isinstance(ix,pd.DatetimeIndex) or ix.tz is None or not ix.is_unique or not ix.is_monotonic_increasing:return False
        try:
            pubs=pd.DatetimeIndex(x.published_at)
            if pubs.tz is None or not (pubs.asi8==ix.asi8).all():return False
        except (ValueError,TypeError):return False
    ticks=fin.index.asi8
    return len(ticks)>1 and bool(((ticks[1:]-ticks[:-1])==14_400_000_000_000).all())

def _independent_nested_event_id(f,fin,kind,i,available_idx):
    """Rebuild exact anchor aggregation and complete episode identity.

    The independent implementation uses integer positions, not production
    identify_event. A contiguous complete toy episode is one market event,
    distinct from the higher-period right-confirmed pivot anchor.
    """
    if kind not in ("support","resistance") or not 1<=i<len(f):return None
    left,right=f.index[i-1],f.index[i]
    a=int(fin.index.searchsorted(left,side="right"));b=int(fin.index.searchsorted(right,side="right"))
    part=fin.iloc[a:b]
    if part.empty or part.index[-1]!=right:return None
    actual=tuple(map(float,(part.open.iloc[0],part.high.max(),part.low.min(),part.close.iloc[-1])))
    expected=tuple(map(float,(f.open.iloc[i],f.high.iloc[i],f.low.iloc[i],f.close.iloc[i])))
    if actual!=expected:return None
    col="low" if kind=="support" else "high";values=list(map(float,part[col]));price=min(values) if kind=="support" else max(values)
    hits=[j for j,val in enumerate(values) if val==price]
    toy=_independent_toy_episode_context(f,fin)
    if len(hits)==1:
        hit=a+hits[0]
        if toy:
            if hit<=0 or available_idx is None or not 0<=available_idx<len(f):return None
            if float(fin.iloc[hit-1][col])==price:return None
            if hit+1<len(fin) and fin.index[hit+1]<=f.index[available_idx] and float(fin.iloc[hit+1][col])==price:return None
        return sha256(f"{kind}|{stamp(fin.index[hit]).isoformat()}|{price.hex()}".encode()).hexdigest()
    if not toy or len(hits)<2:return None
    # Complete interval on four-hour grid; both distinct bounding values
    # inside this anchor interval. Noncontiguous equal hits not one episode.
    interval_ns=stamp(right).value-stamp(left).value;step_ns=14_400_000_000_000
    if interval_ns%step_ns or len(values)!=interval_ns//step_ns or stamp(part.index[0]).value!=stamp(left).value+step_ns:return None
    first,last=hits[0],hits[-1]
    if first==0 or last==len(values)-1 or hits!=list(range(first,last+1)):return None
    payload="|".join((kind,"CONTIGUOUS_EPISODE","SYNTHETIC_RAW_SCENARIO","SYNTHETIC_CONTINUOUS_4H",stamp(part.index[first]).isoformat(),stamp(part.index[last]).isoformat(),price.hex()))
    return sha256(payload.encode()).hexdigest()

def _verified_reaction_event_key(f,z,r,arrays,*,audited_break_indices=()):
    """Every individual reaction must first pass its own independent checks.

    The returned key is ONLY the input to the finest-source identity mapper,
    not a proof that a reaction's geometry, strength, clock or role is valid.
    """
    h,l,c,a=arrays;i=r.anchor_idx
    if i<20 or not a[i-1] or i>=len(f)-1:return None
    kind=z.kind
    v=l[i] if kind=="support" else h[i]
    last=min(len(f)-1,i+5)
    # A role change freezes only the reaction observations available at
    # that break. Accept shortened observations only at a separately
    # independently audited BREAK boundary, never an arbitrary earlier cap.
    if r.last_observed_at!=f.index[last]:
        try:cap=int(f.index.get_loc(r.last_observed_at))
        except (KeyError,TypeError,ValueError):return None
        if not i<cap<last or cap not in audited_break_indices:return None
        last=cap
    values=[(h[j]-v if kind=="support" else v-l[j])/a[i-1] for j in range(i+1,last+1)]
    j=next((k for k,val in enumerate(values,i+1) if val>=.5),None)
    right=1 if z.timeframe=="MN" else 2
    if j is None or r.confirmed_idx!=i+right or r.available_idx!=max(j,i+right) or r.last_observed_at!=f.index[last] or not math.isclose(r.reaction_atr,max([0.]+values),rel_tol=1e-12,abs_tol=1e-12):return None
    return kind,i,r.available_idx


def _verify_reaction(f,fin,z,r,arrays,*,audited_break_indices=()):
    key=_verified_reaction_event_key(f,z,r,arrays,audited_break_indices=audited_break_indices)
    return None if key is None else _independent_nested_event_id(f,fin,*key)


def _new_review_reaction_verifier(f,fin,arrays):
    """One private period-prefix identity cache, discarded after this review.

    The reviewer owns the exact read-only period/finest-prefix frames.
    Neither scope nor memo is accepted from callers. Recheck every reaction,
    including any break-specific shorter observation. Identical identity
    lookup inputs may share the *independent* result (including unknown),
    but invalid or tampered per-reaction inputs never reach the memo.
    """
    memo={}
    def verify(z,r,*,audited_break_indices=()):
        key=_verified_reaction_event_key(f,z,r,arrays,audited_break_indices=audited_break_indices)
        if key is None:return None
        if key not in memo:memo[key]=_independent_nested_event_id(f,fin,*key)
        return memo[key]
    return verify


def _horizontal_role(f,z,arrays):
    # Independent no-breakout proof; converted/failed/pending transitions
    # need separate lifecycle reconstruction, not a current close assertion.
    h,l,c,a=arrays
    if not z.active or z.role_status!="VALID" or "role_conversion" in z.evidence_types:return False
    for i in range(z.confirmed_idx,len(c)):
        prior=a[i-1] if i else None
        if not prior:continue
        if (z.kind=="support" and c[i]<=z.zone_lower-.1*prior) or (z.kind=="resistance" and c[i]>=z.zone_upper+.1*prior):return False
    return True

def _aux_available_index(f,z,method,anchors,arrays):
    """Independently reconstruct first observable raw auxiliary evidence."""
    h,l,c,a=arrays;right=1 if z.timeframe=="MN" else 2
    if method=="density":return len(c)-1
    if method=="gap":return max(anchors)
    if method=="fibonacci":return max(anchors)+right
    if method=="impulse_origin":
        i=anchors[0];base=a[i]
        if not base:return None
        sign=1 if z.kind=="support" else -1
        for j in range(i+1,len(c)):
            if sign*(c[j]-c[j-1])<=0:break
            if j-i>=3 and sign*(c[j]-c[i])>=1.5*base:return j
        return None
    if method not in ("trendline","channel"):return None
    def reacted(i,kind):
        prior=a[i-1] if i else None
        if not prior:return None
        value=l[i] if kind=="support" else h[i]
        hit=next((j for j in range(i+1,min(i+6,len(c))) if (h[j]-value if kind=="support" else value-l[j])>=.5*prior),None)
        return max(hit,i+right) if hit is not None else None
    line_kind=z.kind if method=="trendline" else "resistance" if z.kind=="support" else "support"
    third=reacted(anchors[2],line_kind)
    if method=="trendline":return third
    x,y=anchors[3:]
    times=(third,reacted(x,z.kind),reacted(y,z.kind))
    return max(times) if all(v is not None for v in times) else None

def _raw_aux_integrity(f,z,method,anchors,arrays,points=None):
    """Reject rehashed manufactured IDs/time/qualification in raw evidence."""
    problems=[];identity_method=method
    if method=="fibonacci":
        if points is None or len(points)<2 or tuple(p[0] for p in points[-2:])!=anchors or points[-2][1]==points[-1][1]:
            return ["FIBONACCI_ANCHOR_OR_RATIO_MISMATCH"]
        p,q=points[-2:]
        ratios=[r for r in (.382,.5,.618,.786)
                if math.isclose(q[2]+(p[2]-q[2])*r,z.zone_lower,rel_tol=1e-12,abs_tol=1e-12)
                and z.zone_lower==z.zone_upper]
        if len(ratios)!=1:return ["FIBONACCI_ANCHOR_OR_RATIO_MISMATCH"]
        identity_method=f"fibonacci:{int(round(ratios[0]*1000))}"
    expected_id=sha256((z.timeframe+"|"+z.kind+"|"+identity_method+"|"+repr(tuple(str(f.index[i]) for i in anchors))).encode()).hexdigest()[:20]
    if z.zone_id!=expected_id:problems.append("AUXILIARY_ID_MISMATCH")
    exact_at=_aux_available_index(f,z,method,anchors,arrays)
    if exact_at is None or z.created_idx!=exact_at or z.confirmed_idx!=exact_at:problems.append("AUXILIARY_AVAILABILITY_MISMATCH")
    # Raw auxiliary geometry never declares a verified role, star upgrade,
    # reaction count, parent or version. Those require independent audit.
    if (z.evidence_types!=(method,) or z.active is not False or z.role_status!="AUXILIARY_CANDIDATE" or z.zone_stars!=2. or
            z.test_count!=0 or z.reactions or z.reaction_atr is not None or z.last_test_at is not None or
            z.parent_zone_id is not None or z.parent_stars is not None or z.zone_version!=1 or z.first_recognized_at is not None):
        problems.append("AUXILIARY_RAW_STATE_MISMATCH")
    return problems

def impulse_origin_completion_diagnostic(f,z,anchors,arrays):
    """Legacy threshold/first non-advancing-close geometry diagnostic.

    The user subsequently approved A; this legacy helper alone lacks the
    exact expected calendar and source-availability proof of the new producer.
    Formal role/use remains UNKNOWN; this is not a replacement for that proof.
    Caller must supply the validated market-as-of closed prefix only.
    """
    out={"state":"INVALID_THRESHOLD_GEOMETRY","threshold_idx":None,
         "threshold_at":None,"first_nonadvancing_idx":None,"first_nonadvancing_at":None,
         "market_prefix_last_at":str(f.index[-1]),"formal_completion":"UNKNOWN",
         "formal_role_eligible":False,"clock":"DIAGNOSTIC_NONADVANCING_CLOSE_ONLY"}
    if len(anchors)!=1 or z.kind not in ("support","resistance"):return out
    i=anchors[0];h,l,c,a=arrays
    if not 0<=i<len(c) or not a[i]:return out
    sign=1 if z.kind=="support" else -1
    threshold=None;end_observed=None
    for j in range(i+1,len(c)):
        if sign*(c[j]-c[j-1])<=0:
            end_observed=j;break
        if threshold is None and j-i>=3 and sign*(c[j]-c[i])>=1.5*a[i]:threshold=j
    if threshold is None or threshold!=z.confirmed_idx or threshold!=z.created_idx or f.index[threshold]!=z.confirmed_at or f.index[threshold]!=z.created_at:return out
    if not math.isclose(l[i],z.zone_lower,rel_tol=1e-12,abs_tol=1e-12) or not math.isclose(h[i],z.zone_upper,rel_tol=1e-12,abs_tol=1e-12):return out
    out.update(state="RIGHT_CENSORED_UNCONFIRMED" if end_observed is None else "NONADVANCING_CLOSE_OBSERVED_FORMAL_COMPLETION_UNVERIFIED",
               threshold_idx=threshold,threshold_at=str(f.index[threshold]),first_nonadvancing_idx=end_observed,
               first_nonadvancing_at=None if end_observed is None else str(f.index[end_observed]))
    return out


def _aux_role(f,z,method,anchors,arrays):
    """No complete independent impulse POSITION role proof. Completion is
    a necessary admission step, never a role grant. Threshold-only role use
    and direct promotion based on the approved calculation definition remain
    forbidden.

    Dynamic trendline/channel roles have a separate independent audit. Density,
    Fibonacci and gaps are handled explicitly at the receipt boundary.
    """
    return None

def _gap_lifecycle(z,arrays,synthetic_scope_verified):
    """Only test-sponsored nonmechanical gaps can be classified here."""
    if not synthetic_scope_verified or z.kind not in ("support","resistance"):return "UNKNOWN",None
    j=z.confirmed_idx;h,l,_,_=arrays
    filled=next((i for i in range(j+1,len(h)) if (l[i]<=z.zone_lower if z.kind=="support" else h[i]>=z.zone_upper)),None)
    if filled is not None:return "GAP_FILLED",filled
    untouched=all((l[i]>=z.zone_upper if z.kind=="support" else h[i]<=z.zone_lower) for i in range(j+1,len(h)))
    return ("GAP_UNTOUCHED",j) if untouched else ("UNKNOWN_PARTIAL_FILL",None)

@dataclass(frozen=True)
class IndependentStructureReview:
    instrument_id:str
    as_of:str
    prefix_digest:str
    method_results:tuple
    unresolved:tuple
    verified_horizontal_obstacles:tuple
    verified_auxiliary_obstacles:tuple
    verified_converted_obstacles:tuple
    unresolved_obstacle_candidates:tuple
    verified_exclusions:tuple
    proof_digest:str
    candidate_receipts:tuple=()
    raw_geometry_complete:bool=False
    formal_eligible:bool=False
    obstacle_set_verified:bool=False
    status:str="INDEPENDENT_GEOMETRY_AUDIT_ONLY"
    # Absent preserves the legacy proof-hash schema. When present this is
    # source availability at the requested audit cutoff, NOT evidence of
    # actual historical computation time or authorization.
    availability_cutoff:str|None=None
    def obstacle_interval(self,entry,target):
        """No audited empty inference: an unknown/missing obstacle can block.
        This review never claims complete universe, even outside known boxes.
        """
        if not self.proof_bound() or not all(math.isfinite(float(v)) for v in (entry,target)) or entry==target:
            return {"status":"UNKNOWN","reason":"INVALID_BOUND_PROOF_OR_INTERVAL"}
        lo,hi=sorted((entry,target))
        near=tuple(r for r in self.unresolved_obstacle_candidates if max(lo,r[4])<=min(hi,r[5]))
        return {"status":"UNKNOWN","reason":"UNRESOLVED_NEAR_BARRIER" if near else "COMPLETE_OBSTACLE_UNIVERSE_UNVERIFIED",
                "unresolved_near_barriers":near,"scoped_geometry_status":
                    "UNRESOLVED_BARRIER_IN_INTERVAL" if near else "NO_KNOWN_UNRESOLVED_GEOMETRY_IN_INTERVAL" if self.raw_geometry_complete else "GEOMETRY_UNIVERSE_INCOMPLETE"}
    def proof_bound(self):
        payload=[self.instrument_id,self.as_of,self.prefix_digest,self.method_results,self.unresolved,self.verified_horizontal_obstacles,self.verified_auxiliary_obstacles,self.verified_converted_obstacles,self.unresolved_obstacle_candidates,self.verified_exclusions,self.candidate_receipts,self.raw_geometry_complete,self.formal_eligible,self.obstacle_set_verified,self.status]
        if self.availability_cutoff is not None:
            try:
                if stamp(self.availability_cutoff)<stamp(self.as_of) or any(
                    stamp(r["known_at"])!=stamp(self.availability_cutoff) or stamp(r["market_as_of"])!=stamp(self.as_of)
                    for r in self.candidate_receipts):return False
            except (ValueError,TypeError,KeyError):return False
            payload.append(self.availability_cutoff)
        return self.proof_digest==digest(payload)

def _review_prefix(frames,as_of,*,instrument_id,event_frame,synthetic_gap_scope=None,availability_cutoff=None):
    cut=stamp(as_of)
    deadline=stamp(availability_cutoff) if availability_cutoff is not None else None
    if not instrument_id:raise ValueError("instrument identity required")
    periods=review_periods(instrument_id,frames);finest="D1" if periods==ETF else "H4"
    if deadline is not None and synthetic_gap_scope is not None:
        raise ValueError("EXPLICIT_AVAILABILITY_CANNOT_AUTHORIZE_SYNTHETIC_GAP")
    f={t:prefix(frames[t],cut,instrument_id,availability_cutoff=deadline) for t in periods}
    fin=prefix(event_frame,cut,instrument_id,availability_cutoff=deadline)
    if deadline is not None:
        if (any(not x.timeframe.eq(t).all() for t,x in f.items()) or not fin.timeframe.eq(finest).all()
                or len({x.source_id.iloc[0] for x in [*f.values(),fin]})!=1):
            raise ValueError("EXPLICIT_AVAILABILITY_CROSS_PERIOD_SOURCE_MISMATCH")
    if periods==ETF and (synthetic_gap_scope is not None or not fin.equals(f["D1"])):
        raise ValueError("ETF_EXACT_D1_FINEST_SOURCE_REQUIRED")
    # Explicit fixture-only declaration, never an approval of market rights.
    source_id=synthetic_gap_scope.get("source_id") if isinstance(synthetic_gap_scope,dict) else None
    synthetic_gap_ok=(isinstance(synthetic_gap_scope,dict)
        and synthetic_gap_scope.get("lane")=="SYNTHETIC_ONLY"
        and synthetic_gap_scope.get("instrument_id")==instrument_id
        and instrument_id.startswith("SYNTHETIC_") and isinstance(source_id,str) and source_id.startswith("SYNTHETIC_")
        and synthetic_gap_scope.get("no_corporate_actions") is True
        and bool(synthetic_gap_scope.get("reference"))
        and len(fin)>1 and (fin.index.to_series().diff().iloc[1:]==pd.Timedelta(hours=4)).all()
        and all("source_id" in x and x.source_id.eq(source_id).all() for x in [*f.values(),fin]))
    payload={"instrument_id":instrument_id,"synthetic_gap_scope":synthetic_gap_scope if synthetic_gap_ok else None,
        "prefixes":{t:{"ohlc":list(zip(map(str,x.index),x.open,x.high,x.low,x.close)),
                      "source_id":tuple(map(str,x.source_id)) if "source_id" in x else None,
                      "published_at":tuple(map(str,x.published_at)) if "published_at" in x else None}
                    for t,x in {**f,"finest":fin}.items()}}
    if periods==ETF:payload.update(configured_required_periods=periods,finest_period="D1")
    if deadline is not None:
        payload["market_as_of"]=str(cut);payload["availability_cutoff"]=str(deadline)
        for t,x in {**f,"finest":fin}.items():
            payload["prefixes"][t]["observed_revision_provenance"]=[
                (str(stamp(i)),str(stamp(r.bar_start)),str(stamp(r.bar_end)),str(r.timeframe),
                 int(r.revision),str(stamp(r.revision_published_at)) if "revision_published_at" in x else None,
                 str(stamp(r.retrieved_at))) for i,r in x.iterrows()]
    return cut,f,fin,synthetic_gap_ok,digest(payload)

def review_prefix_digest(frames,as_of,*,instrument_id,event_frame,synthetic_gap_scope=None,availability_cutoff=None):
    """Bind the exact as-of raw OHLC, instrument and source/scope fields."""
    return _review_prefix(frames,as_of,instrument_id=instrument_id,event_frame=event_frame,synthetic_gap_scope=synthetic_gap_scope,availability_cutoff=availability_cutoff)[-1]

def _impulse_completion_expected_calendar(frame,tf,cut,*,synthetic_scope_ok,availability,source_id):
    """Construct expected slots independently of candidate geometry.

    Only the established isolated continuous synthetic calendar or the
    existing actual UTC adapter calendar is recognized here. Unknown market
    calendars cannot be reconstructed by using observed timestamps as expected.
    Actual scope is a component-only read, never a signer/rights attestation.
    """
    if synthetic_scope_ok:
        freqs={"MN":"ME","W1":"W-SUN","D1":"D","H4":"4h"}
        expected=pd.date_range(frame.index[0],cut,freq=freqs[tf])
        return tuple(expected),"SYNTHETIC_ONLY"
    if availability is not None and source_id=="binance_spot_rest":
        from .actual_proof import _calendar_24h
        # Reconstruct the known UTC source clock; the actual-observed lane
        # still requires an externally authenticated source/calendar/registry
        # before any formal role can pass.
        starts=_calendar_24h(frame,tf,cut)
        if len(starts)!=len(frame):raise ValueError("ACTUAL_CALENDAR_SCOPE_MISSING")
        return tuple(frame.index),"ACTUAL_OBSERVED"
    return (),None

def review_automatic_structure(frames,as_of,*,instrument_id,event_frame,detected=None,synthetic_gap_scope=None,availability_cutoff=None):
    cut,f,fin,synthetic_gap_ok,prefix_hash=_review_prefix(frames,as_of,instrument_id=instrument_id,event_frame=event_frame,synthetic_gap_scope=synthetic_gap_scope,
                                                         availability_cutoff=availability_cutoff)
    availability=stamp(availability_cutoff) if availability_cutoff is not None else None
    if detected is None:detected=calculate_automatic_structure(f,cut,event_frame=fin,include_raw_evidence=True)
    raw=detected.get("raw_method_evidence")
    if not isinstance(raw,dict) or set(raw)!=set(TF):raise ValueError("exact raw method evidence missing")
    if tuple(f)==ETF and not detector_scope_matches(detected,tuple(f)):
        raise ValueError("ETF_DETECTOR_OMITTED_H4_SCOPE_NOT_EMPTY")
    rows=[];unknown=[];verified=[];aux_verified=[];converted_verified=[];unresolved_candidates=[];excluded=[];bad_nesting=set();receipts=[]
    # Exact same-source aggregation, independently of event mapper. The
    # first supplied period bar may start before the source prefix.
    for t,x in f.items():
        for j in range(0 if "bar_start" in x else 1,len(x)):
            left=stamp(x.iloc[j].bar_start) if "bar_start" in x else x.index[j-1]
            right=x.index[j]
            a=fin.iloc[fin.index.searchsorted(left,side="right"):fin.index.searchsorted(right,side="right")]
            r=x.iloc[j]
            if a.empty or a.index[-1]!=right or tuple(map(float,(a.open.iloc[0],a.high.max(),a.low.min(),a.close.iloc[-1])))!=tuple(map(float,(r.open,r.high,r.low,r.close))):
                unknown.append(t+":SOURCE_NESTING_MISMATCH");bad_nesting.add(t);break
    for t in f:
        if set(raw[t])!=set(METHODS):raise ValueError("missing method evidence: "+t)
        expected,points,exact_geometry=oracle(f[t],t,include_points=True,include_exact_geometry=True);arrays=_tr_atr(f[t]);active_geometries=[];horizontal_audit_complete=True;index={stamp(v):i for i,v in enumerate(f[t].index)}
        # Exact source-prefix, one cache per independent period review.
        verify_reaction=_new_review_reaction_verifier(f[t],fin,arrays)
        impulse_source=str(f[t].source_id.iloc[0]) if "source_id" in f[t] else None
        try:
            impulse_expected,impulse_lane=_impulse_completion_expected_calendar(f[t],t,cut,synthetic_scope_ok=synthetic_gap_ok,
                availability=availability,source_id=impulse_source)
        except (ValueError,TypeError,KeyError,AttributeError,RuntimeError):
            impulse_expected,impulse_lane=(),None
        for m in METHODS:
            actual=[];seen=set();ids=set();invalid=[];local_verified=[];local_aux=[];local_converted=[];local_unresolved=[];local_excluded=[];role_paths=[];local_receipts=[]
            if t in bad_nesting:invalid.append("SOURCE_NESTING_MISMATCH")
            if m=="fibonacci":
                if horizontal_audit_complete:
                    expected[m]=[g for g in expected[m] if any(max(0.,lo-g[1],g[1]-hi)<=.25*arrays[3][-1] for lo,hi in active_geometries)]
                else:invalid.append("ACTIVE_PARENT_ROLE_UNVERIFIED")
            completion_batch=None
            if m=="impulse_origin" and impulse_lane is not None and impulse_expected and t not in bad_nesting:
                from .section_12_4_completion import audit_section_12_4_completion_batch
                completion_batch=audit_section_12_4_completion_batch(f[t],raw[t][m],expected_bar_ends=impulse_expected,
                    market_as_of=f[t].index[-1],decision_at=cut if availability is None else availability,
                    instrument_id=instrument_id,source_id=impulse_source,lane=impulse_lane)
            for zone_idx,z in enumerate(raw[t][m]):
                try:
                    anchors=tuple(index[stamp(v)] for v in z.anchor_dates)
                    if z.timeframe!=t or z.evidence_types[0]!=m or stamp(z.created_at)>cut or stamp(z.confirmed_at)>cut:raise ValueError("future or wrong method")
                    if z.zone_id in ids:invalid.append("DUPLICATE_ID")
                    ids.add(z.zone_id)
                    if not 0<=z.created_idx<=z.confirmed_idx<len(f[t]) or stamp(f[t].index[z.created_idx])!=stamp(z.created_at) or stamp(f[t].index[z.confirmed_idx])!=stamp(z.confirmed_at):raise ValueError("time index mismatch")
                    if not anchors:raise ValueError("missing anchors")
                    right=1 if t=="MN" else 2
                    earliest=max(anchors)+(right if m in ("horizontal","trendline","channel","fibonacci") else 0)
                    if z.confirmed_idx<earliest or (m=="density" and z.confirmed_idx!=len(f[t])-1) or (m=="gap" and z.confirmed_idx!=max(anchors)):
                        raise ValueError("method evidence backdated")
                    if m!="horizontal":invalid.extend(_raw_aux_integrity(f[t],z,m,anchors,arrays,points))
                    for rr in z.reactions:
                        if not 0<=rr.anchor_idx<rr.confirmed_idx<=rr.available_idx<len(f[t]) or stamp(f[t].index[rr.anchor_idx])!=stamp(rr.anchor_at) or stamp(f[t].index[rr.confirmed_idx])!=stamp(rr.confirmed_at) or stamp(rr.last_observed_at)>cut or rr.state!="CONFIRMED" or rr.reaction_atr is None or rr.reaction_atr<.5:
                            invalid.append("REACTION_CAUSALITY_INVALID")
                    # Converted horizontal roles need separate lifecycle proof.
                    kind=z.kind
                    role=None
                    if m=="horizontal":
                        role=audit_horizontal_role(f[t],z)
                        role_paths.append((z.zone_id,asdict(role)))
                        if role.state!="MATCH":invalid.append("ROLE_LIFECYCLE_MISMATCH")
                        elif role.original_kind:
                            kind=role.original_kind
                            if role.expected_status=="VALID":active_geometries.append((z.zone_lower,z.zone_upper))
                    if m=="horizontal":
                        signature,geometry_dispatch_witness=independent_geometry_signature(kind,z.zone_lower,z.zone_upper,anchors,exact_oracle_rows=exact_geometry[m])
                    else:
                        signature=(kind,round(z.zone_lower,10),round(z.zone_upper,10),anchors);geometry_dispatch_witness=None
                    if signature in seen:invalid.append("DUPLICATE_GEOMETRY")
                    # Only verified unconverted horizontal roles may enter
                    # the narrow audited candidate set. Exact reaction IDs,
                    # magnitude and first available close are independently
                    # recalculated; truncation of >5 stored reactions blocks
                    # exact test-count proof.
                    event_zone=replace(z,kind=kind) if m=="horizontal" and kind!=z.kind else z
                    breaks=tuple(p[1] for p in role.event_path if p[0]=="BREAK") if role is not None and role.state=="MATCH" else ()
                    full_reactions=z.reactions
                    if role is not None and role.state=="MATCH":
                        full_reactions=tuple(Reaction(f[t].index[i],f[t].index[q],f[t].index[end],i,q,j,v,state)
                                             for i,q,j,v,state,end in role.retained_ledger)
                    event_ids=tuple(verify_reaction(event_zone,r,audited_break_indices=breaks) for r in full_reactions)
                    dynamic=None;reaction_roles=tuple(kind for _ in full_reactions)
                    if m in ("trendline","channel"):
                        dynamic=audit_dynamic_role(f[t],z,m)
                        # A channel third test belongs to the base line;
                        # its reaction identity cannot be credited to the
                        # opposing channel boundary.
                        full_reactions=tuple(Reaction(f[t].index[i],f[t].index[q],f[t].index[end],i,q,j,v,"CONFIRMED")
                                             for _,i,q,j,v,end in dynamic.reaction_ledger)
                        reaction_roles=tuple(r[0] for r in dynamic.reaction_ledger)
                        event_ids=tuple(verify_reaction(replace(z,kind=k),r) for k,r in zip(reaction_roles,full_reactions))
                        role_paths.append((z.zone_id,asdict(dynamic)))
                    retest=None
                    if role is not None and role.state=="MATCH" and role.expected_status=="VALID" and "role_conversion" in z.evidence_types:
                        event=next((p for p in reversed(role.event_path) if p[0]=="RETEST_CONFIRMED"),None)
                        if event and event[1]==z.created_idx and event[2]==z.kind and event[1]>0 and len(event_ids)==z.test_count and all(event_ids) and len(set(event_ids))==len(event_ids):
                            j=event[1];a=fin.iloc[fin.index.searchsorted(f[t].index[j-1],side="right"):fin.index.searchsorted(f[t].index[j],side="right")]
                            series=a.low if z.kind=="support" else a.high
                            v=series.min() if z.kind=="support" else series.max()
                            hit=series[series==v]
                            if len(hit)==1 and v==(arrays[1][j] if z.kind=="support" else arrays[0][j]):
                                # Retest identity is separate from original
                                # reaction tests and never raises their count.
                                retest=(event_ids,digest(["ROLE_RETEST",str(hit.index[0]),z.kind,float(v),z.zone_id]),digest(asdict(role)))
                    expected_anchors=[]
                    if m=="horizontal":
                        h,l,c,atrs=arrays
                        def reacted(p):
                            i,kind,v,_=p
                            prior=atrs[i-1] if i else None
                            return prior and any((h[j]-v if kind=="support" else v-l[j])>=.5*prior for j in range(i+1,min(i+6,len(c))))
                        expected_anchors=[p[0] for p in points if p[1]==kind and p[0] in anchors and reacted(p)]
                        for p in points:
                            if p[1]==kind and p[0]>max(anchors) and p[0]-(expected_anchors[-1] if expected_anchors else max(anchors))>=5 and z.zone_lower<=p[2]<=z.zone_upper and reacted(p):expected_anchors.append(p[0])
                    exact=(m=="horizontal" and role is not None and role.state=="MATCH" and _horizontal_role(f[t],z,arrays)
                           and expected_anchors==[r.anchor_idx for r in full_reactions]
                           and len(event_ids)==z.test_count and z.test_count>0
                           and all(event_ids) and len(set(event_ids))==len(event_ids)
                           and all(b.anchor_idx-a.anchor_idx>=5 for a,b in zip(full_reactions,full_reactions[1:])))
                    record=(t,m,z.zone_id,z.kind,z.zone_lower,z.zone_upper,str(z.confirmed_at))
                    disposition="UNKNOWN";basis="ROLE_OR_INDEPENDENCE_UNVERIFIED"
                    if exact:
                        local_verified.append(record+(event_ids,));disposition="VERIFIED_HORIZONTAL";basis="EXACT_ROLE_AND_REACTION_IDS"
                    elif retest is not None:
                        local_converted.append(record+(retest,));disposition="VERIFIED_CONVERTED";basis="ORIGINAL_REACTION_AND_SEPARATE_RETEST"
                    elif role is not None and role.state=="MATCH" and role.expected_status in ("FAILED_BREAK","CONVERSION_EXPIRED","TESTING","CONVERSION_PENDING"):
                        local_excluded.append(record+(role.expected_status,digest(asdict(role))))
                        disposition="EXCLUDED_THIS_CUTOFF";basis=role.expected_status
                    else:
                        aux=None if dynamic is not None else _aux_role(f[t],z,m,anchors,arrays)
                        if dynamic is not None:
                            if dynamic.state=="VERIFIED" and event_ids and all(event_ids) and len(set(event_ids))==len(event_ids):
                                aux=("DYNAMIC_GEOMETRY_ROLE_UNBROKEN_AS_OF",dynamic.known_idx,digest(asdict(dynamic)))
                            else:basis=dynamic.reasons[0] if dynamic.reasons else "DYNAMIC_REACTION_IDENTITY_UNVERIFIED"
                        # Ch29 accepts density with clear historical evidence.
                        # Six or more independently enumerated close points
                        # establish a barrier in either direction, not a
                        # support/resistance conversion or star claim.
                        if m=="density" and len(set(anchors))>=6 and all(z.zone_lower<=arrays[2][i]<z.zone_upper for i in anchors):
                            aux=("AUDITED_HISTORICAL_DENSITY_BOTH_ROLES",z.confirmed_idx,tuple(str(f[t].index[i]) for i in anchors))
                            record=(t,m,z.zone_id,"both",z.zone_lower,z.zone_upper,str(z.confirmed_at))
                        if m=="gap" and synthetic_gap_ok:
                            gap_state,gap_index=_gap_lifecycle(z,arrays,synthetic_gap_ok)
                            if gap_state=="GAP_FILLED":
                                local_excluded.append(record+("GAP_FILLED",digest([str(f[t].index[gap_index]),synthetic_gap_scope])))
                                disposition="EXCLUDED_THIS_CUTOFF";basis="GAP_FILLED"
                            elif gap_state=="GAP_UNTOUCHED":
                                aux=("SYNTHETIC_NONMECHANICAL_GAP_UNTOUCHED",gap_index,digest(synthetic_gap_scope))
                        if disposition!="EXCLUDED_THIS_CUTOFF":
                            if aux is not None:
                                local_aux.append(record+(aux,));disposition="VERIFIED_AUXILIARY";basis=aux[0]
                            else:local_unresolved.append(record)
                    if m=="impulse_origin":
                        completion=impulse_origin_completion_diagnostic(f[t],z,anchors,arrays)
                        basis=completion["state"]
                        completion_A=None;completion_cutoff_exclusion=None
                        if completion_batch is not None:
                            from .section_12_4_completion import completion_receipt_hash_bound
                            completion_A=completion_batch[zone_idx]
                            if not completion_receipt_hash_bound(completion_A):raise ValueError("IMPULSE_COMPLETION_PROOF_INTEGRITY")
                            basis=completion_A["status"]
                            # The approved completion does NOT change disposition
                            # or role/reaction identity. A complete proof only
                            # opens the separately audited position qualification.
                            # In the fully observed synthetic calendar only,
                            # exact noncompletion is a distinct cutoff-only
                            # negative; the future remains right censored.
                            from .section_12_4_completion import bind_current_cutoff_noncompletion
                            completion_cutoff_exclusion=bind_current_cutoff_noncompletion(completion_A,z,
                                expected_bar_ends=impulse_expected,review_prefix_sha256=prefix_hash,review_market_at=cut,
                                review_decision_at=cut if availability is None else availability)
                            if completion_cutoff_exclusion is not None:
                                if disposition!="UNKNOWN" or record not in local_unresolved:
                                    raise ValueError("IMPULSE_NONCOMPLETION_CONFLICTING_ROLE")
                                local_unresolved.remove(record)
                                local_excluded.append(record+("SECTION_12_4_COMPLETE_PUSH_NOT_YET_KNOWN",
                                    completion_cutoff_exclusion["witness_sha256"]))
                                disposition="EXCLUDED_THIS_CUTOFF"
                        else:
                            basis="IMPULSE_COMPLETION_CALENDAR_OR_SOURCE_NOT_ESTABLISHED"
                    local_receipts.append({"timeframe":t,"method":m,"zone_id":z.zone_id,"geometry":(z.zone_lower,z.zone_upper),
                        "original_role":kind,"current_role":record[3],"raw_active":z.active,
                        "role_status":role.expected_status if role is not None and role.state=="MATCH" else "UNKNOWN",
                        "known_at":str(cut if availability is None else availability),"raw_confirmed_at":str(z.confirmed_at),"raw_digest":digest(asdict(z)),
                        "role_path":role.event_path if role is not None and role.state=="MATCH" else (),
                        "role_audit_digest":digest(asdict(role)) if role is not None else None,
                        "dynamic_role_audit":asdict(dynamic) if dynamic is not None else None,"reaction_roles":reaction_roles,
                        "reaction_event_ids":event_ids,"reaction_ledger":tuple((r.anchor_idx,r.confirmed_idx,r.available_idx,r.reaction_atr,str(r.last_observed_at)) for r in full_reactions),
                        "disposition":disposition,"basis":basis})
                    if geometry_dispatch_witness is not None:
                        local_receipts[-1]["geometry_round_dispatch_witness"]=geometry_dispatch_witness
                    if m=="density":
                        from .density_width_evidence import density_grid_width_witness
                        witness=density_grid_width_witness(f[t],z,anchors,arrays,prefix_sha256=prefix_hash,
                            raw_digest=local_receipts[-1]["raw_digest"])
                        if witness is not None:local_receipts[-1]["density_grid_width_witness"]=witness
                    if dynamic is not None and dynamic.recognition is not None:
                        # Origin geometry is a market-prefix reconstruction,
                        # not an actual historical registry version or
                        # publication timestamp. Bind the independently
                        # nested reaction identities without substituting
                        # current-cutoff maximum magnitude into origin proof.
                        dr=dynamic.recognition
                        ids_ok=bool(event_ids and len(event_ids)==len(dr["causal_reactions_at_own_availability"])
                                    and all(event_ids) and len(set(event_ids))==len(event_ids))
                        witness={"origin_recognition_sha256":dr["recognition_sha256"],
                                 "source_event_ids":event_ids if ids_ok else (),
                                 "same_source_reaction_identity_verified":ids_ok,
                                 "current_review_prefix_sha256":prefix_hash,
                                 "current_market_as_of":str(cut),
                                 "actual_historical_registry_known_time_verified":False,
                                 "formal_role_or_version_verified":False}
                        local_receipts[-1]["dynamic_recognition_source_witness"]={**witness,"witness_sha256":digest(witness)}
                    if m=="impulse_origin":
                        local_receipts[-1]["impulse_completion_diagnostic"]=completion
                        local_receipts[-1]["impulse_completion"]=completion_A
                        if completion_cutoff_exclusion is not None:
                            local_receipts[-1]["impulse_cutoff_noncompletion_witness"]=completion_cutoff_exclusion
                    if availability is not None:
                        local_receipts[-1]["market_as_of"]=str(cut)
                        local_receipts[-1]["clock_scope"]="SOURCE_AVAILABILITY_AS_OF_ONLY_NOT_HISTORICAL_OBSERVATION"
                    seen.add(signature);actual.append(signature)
                except (KeyError,IndexError,ValueError,TypeError):invalid.append("RAW_EVIDENCE_INVALID")
            reported=detected.get("method_reviews",{}).get(t,{}).get(m,{})
            if reported.get("candidate_digest")!=digest([asdict(z) for z in raw[t][m]]) or reported.get("candidate_count")!=len(actual):invalid.append("DETECTOR_DIGEST_MISMATCH")
            mismatch=Counter(expected[m])!=Counter(actual)
            state="UNKNOWN" if invalid or mismatch else "GEOMETRY_MATCH"
            if m=="horizontal" and (mismatch or invalid):horizontal_audit_complete=False
            if m=="fibonacci" and (actual or expected[m]):state="UNKNOWN";invalid.append("FIBONACCI_SUPPLEMENT_ROLE_UNVERIFIED")
            if reported.get("status")=="UNKNOWN":invalid.append("ROLE_OR_EXCLUSION_UNVERIFIED")
            if invalid:state="UNKNOWN"
            if state=="UNKNOWN":
                unknown.append(f"{t}:{m}")
                # A known valid individual does not imply complete method.
                if not mismatch and set(invalid)<= {"ROLE_OR_EXCLUSION_UNVERIFIED"}:
                    verified.extend(local_verified);aux_verified.extend(local_aux);converted_verified.extend(local_converted);excluded.extend(local_excluded)
                else:
                    unresolved_candidates.extend(x[:-1] for x in local_verified)
                    unresolved_candidates.extend(x[:-1] for x in local_aux)
                    unresolved_candidates.extend(x[:-1] for x in local_converted)
                    unresolved_candidates.extend(x[:-2] for x in local_excluded)
            else:
                verified.extend(local_verified);aux_verified.extend(local_aux);converted_verified.extend(local_converted);excluded.extend(local_excluded)
            unresolved_candidates.extend(local_unresolved)
            if mismatch or set(invalid)-{"ROLE_OR_EXCLUSION_UNVERIFIED"}:
                for rr in local_receipts:rr.update(disposition="UNKNOWN",basis="METHOD_OR_SOURCE_PROOF_INCOMPLETE")
            receipts.extend(local_receipts)
            geometry_match=not mismatch and not set(invalid)&{"DUPLICATE_ID","DUPLICATE_GEOMETRY","RAW_EVIDENCE_INVALID","DETECTOR_DIGEST_MISMATCH","ACTIVE_PARENT_ROLE_UNVERIFIED","SOURCE_NESTING_MISMATCH","AUXILIARY_ID_MISMATCH","AUXILIARY_AVAILABILITY_MISMATCH","AUXILIARY_RAW_STATE_MISMATCH","FIBONACCI_ANCHOR_OR_RATIO_MISMATCH"}
            missing=sum((Counter(expected[m])-Counter(actual)).values())
            excess=sum((Counter(actual)-Counter(expected[m])).values())
            independent_role_status=("GEOMETRY_SET_INCOMPLETE" if not geometry_match else
                "AUDITED_EMPTY_RAW_GEOMETRY" if not actual else
                "ROLE_EXCLUSIONS_RESOLVED" if not local_unresolved and len(local_verified)+len(local_aux)+len(local_converted)+len(local_excluded)==len(actual) and not set(invalid)-{"ROLE_OR_EXCLUSION_UNVERIFIED"} else "UNRESOLVED_ROLES_OR_EXCLUSIONS")
            rows.append((t,m,state,len(expected[m]),len(actual),tuple(sorted(set(invalid))),digest(actual),digest(expected[m]),digest(role_paths),missing,excess,independent_role_status,geometry_match))
    unresolved=tuple(unknown)+("INDEPENDENT_ROLE_LIFECYCLE_AND_FROZEN_FUSION_REQUIRED","COMPLETE_OBSTACLE_UNIVERSE_NOT_PROVED")
    geometry_complete=len(rows)==len(f)*len(METHODS) and all(r[-1] for r in rows) and not any("SOURCE_NESTING_MISMATCH" in x for x in unknown)
    payload=[instrument_id,str(cut),prefix_hash,tuple(rows),unresolved,tuple(verified),tuple(aux_verified),tuple(converted_verified),tuple(unresolved_candidates),tuple(excluded),tuple(receipts),geometry_complete,False,False,"INDEPENDENT_GEOMETRY_AUDIT_ONLY"]
    if availability is not None:payload.append(str(availability))
    return IndependentStructureReview(instrument_id,str(cut),prefix_hash,tuple(rows),unresolved,tuple(verified),tuple(aux_verified),tuple(converted_verified),tuple(unresolved_candidates),tuple(excluded),digest(payload),tuple(receipts),geometry_complete,
                                      availability_cutoff=None if availability is None else str(availability))
