"""Scalar independent audit of horizontal candidate role lifecycle.

Reconstructs the originating pivot set, fixed geometry, later independent
tests, initial effective time and break/retest/failure/expiry progression from
raw prefix OHLC only. No production pivots, ATR, role or star helpers. It
compares the complete lifecycle payload rather than trusting active flags.
A role match is not a market-calendars, source-permission or full obstacle
universe approval.
"""
from dataclasses import dataclass
from hashlib import sha256
import math
import pandas as pd

@dataclass(frozen=True)
class RoleAudit:
    state:str
    original_kind:str|None
    expected_role:str|None
    expected_status:str|None
    event_path:tuple
    reaction_anchors:tuple
    reasons:tuple
    retained_ledger:tuple=()

def _close(a,b):
    if a is None or b is None:return a is b
    return math.isclose(float(a),float(b),rel_tol=1e-12,abs_tol=1e-12)

def _stars(tf,n):
    if tf=="MN":return 4. if n>=3 else 3.5 if n else 1.
    if tf=="W1":return 4. if n>=3 else 3.5 if n>=2 else 3. if n else 1.
    return 3. if n>=2 else 1.

def _pivots(values,kind,right):
    """Independently identify rightmost plateau pivot and consolidate."""
    found=[];n=len(values)
    cmp=(lambda x,y:x<y) if kind=="support" else (lambda x,y:x>y)
    j=0
    while j<n:
        left=j
        while j+1<n and values[j+1]==values[left]:j+=1
        if left>=right and j+right<n and all(cmp(values[j],x) for x in values[left-right:left]+values[j+1:j+1+right]):
            if not found or j-found[-1]>=3:found.append(j)
            elif cmp(values[j],values[found[-1]]):found[-1]=j
        j+=1
    return found

def audit_horizontal_role(frame,zone):
    """Return explicit MATCH/REJECTED, never silently infer exclusion."""
    if not isinstance(frame,pd.DataFrame) or len(frame)<20 or not frame.index.is_unique or not frame.index.is_monotonic_increasing:
        return RoleAudit("REJECTED",None,None,None,(),(),("INVALID_RAW_PREFIX",))
    tf=zone.timeframe;right=1 if tf=="MN" else 2
    if tf not in ("MN","W1","D1","H4"):raise ValueError("unknown period")
    try:
        o,h,l,c=(list(map(float,frame[k])) for k in ("open","high","low","close"))
        if any(not all(math.isfinite(x) and x>0 for x in row) or row[2]>min(row[0],row[3]) or row[1]<max(row[0],row[3]) for row in zip(o,h,l,c)):raise ValueError()
        anchors=tuple(int(frame.index.get_loc(i)) for i in zone.anchor_dates)
        if len(anchors) not in (1,2) or (len(anchors)==1 and tf not in ("MN","W1")) or (len(anchors)==2 and anchors[1]-anchors[0]<5):raise ValueError()
    except (ValueError,TypeError,KeyError):
        return RoleAudit("REJECTED",None,None,None,(),(),("INVALID_ANCHOR_OR_OHLC",))
    n=len(c);tr=[h[0]-l[0]]
    for j in range(1,n):tr.append(max(h[j]-l[j],abs(h[j]-c[j-1]),abs(l[j]-c[j-1])))
    atr=[None]*19+[math.fsum(tr[j-19:j+1])/20 for j in range(19,n)]
    created=max(anchors)+right
    if created>=n or not atr[created]:return RoleAudit("REJECTED",None,None,None,(),(),("ANCHOR_NOT_CAUSALLY_CONFIRMED",))
    choices=[]
    for kind,series in (("support",l),("resistance",h)):
        pivots=_pivots(series,kind,right)
        if not all(a in pivots for a in anchors):continue
        values=[series[i] for i in anchors]
        if max(values)-min(values)>.5*atr[created]:continue
        lo,hi=min(values)-.1*atr[created],max(values)+.1*atr[created]
        # ID incorporates original side and anchors, not current (converted)
        # role. It is an integrity comparison, not a source authentication.
        zid=sha256((tf+"|"+kind+"|horizontal|"+repr(tuple(str(frame.index[i]) for i in anchors))).encode()).hexdigest()[:20]
        if zid==zone.zone_id and _close(lo,zone.zone_lower) and _close(hi,zone.zone_upper):choices.append((kind,pivots,series,lo,hi))
    if len(choices)!=1:return RoleAudit("REJECTED",None,None,None,(),(),("ORIGIN_GEOMETRY_OR_ID_MISMATCH",))
    original,pivots,series,lo,hi=choices[0]
    def reaction(i):
        last=min(n-1,i+5);a=atr[i-1] if i else None
        if not a:return (i,i+right,None,None,"UNKNOWN",last)
        magnitudes=[(h[j]-series[i] if original=="support" else series[i]-l[j])/a for j in range(i+1,last+1)]
        hit=next((j for j,v in enumerate(magnitudes,i+1) if v>=.5),None)
        return (i,i+right,max(i+right,hit) if hit is not None else None,max([0.]+magnitudes),
                "CONFIRMED" if hit is not None else "FAILED" if last==i+5 else "TESTING",last)
    initial=[reaction(i) for i in anchors]
    if any(r[4]=="FAILED" for r in initial):return RoleAudit("REJECTED",original,None,None,(),(),("FAILED_ORIGIN_REACTION",))
    active=all(r[4]=="CONFIRMED" for r in initial)
    confirmed=max(r[2] if r[2] is not None else r[1] for r in initial)
    valid=[r for r in initial if r[4]=="CONFIRMED"]
    last=anchors[-1]
    for i in pivots:
        if i-last<5 or i<=anchors[-1] or not lo<=series[i]<=hi:continue
        r=reaction(i)
        if r[4]!="CONFIRMED":continue
        valid.append(r);last=i
    count=len(valid);ledger=list(valid);stored=valid[-5:];stars=_stars(tf,count);version=2 if active and confirmed>created else 1
    role=original;status="VALID" if active else "TESTING";converted=False
    path=[("ORIGIN_CONFIRMED" if active else "ORIGIN_TESTING",confirmed,role,version)]
    # Scalar chronological automaton: no forward search, no future bar used.
    pending=None
    if active:
        for i in range(confirmed,n):
            prior=atr[i-1] if i else None
            if not prior:continue
            if pending is None:
                crossing=c[i]>=hi+.1*prior if role=="resistance" else c[i]<=lo-.1*prior
                if crossing:
                    historical=[]
                    for r in ledger:
                        j,q,available,mag,state,observed=r
                        if available is None or available>i:continue
                        if observed>i:
                            observed=min(i,j+5);a=atr[j-1]
                            moves=[(h[k]-series[j] if original=="support" else series[j]-l[k])/a for k in range(j+1,observed+1)]
                            mag=max([0.]+moves)
                        historical.append((j,q,available,mag,state,observed))
                    ledger=historical
                    count=len(ledger);stored=ledger[-5:]
                    stars=max(1.,_stars(tf,count)-.5)
                    version+=1;status="CONVERSION_PENDING";active=False;pending=i
                    path.append(("BREAK",i,role,version))
                continue
            failure=c[i]<lo if role=="resistance" else c[i]>hi
            if failure:
                version+=1;status="FAILED_BREAK";path.append(("FAILED_BREAK",i,role,version));break
            touch=l[i]<=hi and h[i]>=lo
            recross=(c[i]>hi and c[i]>o[i]) if role=="resistance" else (c[i]<lo and c[i]<o[i])
            if touch and recross:
                role="support" if role=="resistance" else "resistance"
                version+=1;status="VALID";active=True;converted=True
                stars=_stars(tf,count);confirmed=created=i;pending=None
                path.append(("RETEST_CONFIRMED",i,role,version));continue
            if i-pending>=6:
                version+=1;status="CONVERSION_EXPIRED";path.append(("CONVERSION_EXPIRED",i,role,version));break
    mismatch=[]
    expected=(role,status,active,count,stars,version,confirmed,created,converted)
    actual=(zone.kind,zone.role_status,zone.active,zone.test_count,zone.zone_stars,zone.zone_version,zone.confirmed_idx,zone.created_idx,"role_conversion" in zone.evidence_types)
    if expected!=actual:mismatch.append("ROLE_VERSION_COUNT_OR_TIME_MISMATCH")
    if zone.created_at!=frame.index[created] or zone.confirmed_at!=frame.index[confirmed] or zone.first_recognized_at!=frame.index[max(anchors)+right] or tuple(zone.anchor_confirmation_dates)!=tuple(frame.index[i+right] for i in anchors):mismatch.append("ANCHOR_TIME_MISMATCH")
    if not _close(zone.reaction_atr,max((r[3] for r in ledger),default=None)):mismatch.append("REACTION_MAGNITUDE_MISMATCH")
    if zone.last_test_at!=(frame.index[stored[-1][0]] if stored else None):mismatch.append("LAST_TEST_MISMATCH")
    if len(zone.reactions)!=len(stored):mismatch.append("REACTION_SET_MISMATCH")
    else:
        for actual_r,r in zip(zone.reactions,stored):
            i,q,j,v,state,end=r
            if (actual_r.anchor_idx,actual_r.confirmed_idx,actual_r.available_idx,actual_r.state)!=(i,q,j,state) or not _close(actual_r.reaction_atr,v) or (actual_r.anchor_at,actual_r.confirmed_at,actual_r.last_observed_at)!=(frame.index[i],frame.index[q],frame.index[end]):
                mismatch.append("REACTION_SET_MISMATCH");break
    return RoleAudit("MATCH" if not mismatch else "REJECTED",original,role,status,tuple(path),
                     tuple(r[0] for r in stored),tuple(mismatch),tuple(ledger) if not mismatch else ())

@dataclass(frozen=True)
class DynamicRoleAudit:
    state:str
    original_role:str|None
    known_idx:int|None
    projected_boundary:float|None
    event_path:tuple
    reaction_ledger:tuple
    reasons:tuple
    recognition:dict|None=None

def audit_dynamic_role(frame,zone,method):
    """Independently classify a projected line/channel at the closed prefix.

    Ch12.5 geometry and reaction proofs; conservative dynamic application of
    the Ch13.2 break/retest rule. A retested opposite role is UNKNOWN, not
    a promoted dynamic conversion. Dynamic break paths are diagnostic only: the specification does not
    authorize an expiry window or permanent failed-break exclusion.
    """
    def unknown(reason,path=(),known=None,value=None,events=(),recognition=None):
        return DynamicRoleAudit("UNKNOWN",zone.kind,known,value,tuple(path),tuple(events),(reason,),recognition)
    tf=zone.timeframe;right=1 if tf=="MN" else 2
    if method not in ("trendline","channel") or tf not in ("MN","W1","D1","H4") or zone.kind not in ("support","resistance"):
        return unknown("DYNAMIC_METHOD_OR_ROLE_INVALID")
    if (not isinstance(frame,pd.DataFrame) or not isinstance(frame.index,pd.DatetimeIndex)
        or frame.index.tz is None or "is_closed" not in frame or not frame.is_closed.isin([True,1]).all()):
        return unknown("DYNAMIC_CLOSED_SOURCE_PREFIX_REQUIRED")
    if (zone.evidence_types!=(method,) or zone.active is not False or zone.role_status!="AUXILIARY_CANDIDATE"
        or zone.zone_version!=1 or zone.zone_stars!=2. or zone.test_count!=0 or zone.reactions
        or zone.reaction_atr is not None or zone.last_test_at is not None or zone.first_recognized_at is not None
        or zone.parent_zone_id is not None or zone.parent_stars is not None):
        return unknown("DYNAMIC_RAW_CANDIDATE_STATE_MISMATCH")
    try:
        o,h,l,c=(list(map(float,frame[k])) for k in ("open","high","low","close"))
        anchors=tuple(int(frame.index.get_loc(t)) for t in zone.anchor_dates)
    except (KeyError,TypeError,ValueError):return unknown("DYNAMIC_INPUT_INVALID")
    n=len(c)
    if n<20 or len(anchors)!=(3 if method=="trendline" else 5) or not frame.index.is_monotonic_increasing or not frame.index.is_unique:
        return unknown("DYNAMIC_INPUT_INVALID")
    if any(not all(math.isfinite(v) and v>0 for v in row) or row[2]>min(row[0],row[3]) or row[1]<max(row[0],row[3]) for row in zip(o,h,l,c)):
        return unknown("DYNAMIC_OHLC_INVALID")
    tr=[h[0]-l[0]]+[max(h[j]-l[j],abs(h[j]-c[j-1]),abs(l[j]-c[j-1])) for j in range(1,n)]
    atr=[None]*19+[math.fsum(tr[j-19:j+1])/20 for j in range(19,n)]
    u,v,w=anchors[:3]
    if not 0<=u<v<w<n:return unknown("DYNAMIC_ANCHOR_ORDER")
    base_role=zone.kind if method=="trendline" else "resistance" if zone.kind=="support" else "support"
    seq=l if base_role=="support" else h
    if not all(j in _pivots(seq,base_role,right) for j in (u,v,w)):
        return unknown("DYNAMIC_UNCONFIRMED_ANCHOR")
    slope=(seq[v]-seq[u])/(v-u)
    project=lambda j:seq[u]+slope*(j-u)
    def reaction(j,kind):
        if not 0<j<n-right or not atr[j-1]:return None
        price=l[j] if kind=="support" else h[j];last=min(n-1,j+5)
        moves=[(h[k]-price if kind=="support" else price-l[k])/atr[j-1] for k in range(j+1,last+1)]
        hit=next((k for k,m in enumerate(moves,j+1) if m>=.5),None)
        return None if hit is None else (kind,j,j+right,max(hit,j+right),max([0.]+moves),last)
    third=reaction(w,base_role)
    if third is None or abs(seq[w]-project(w))>.25*atr[w-1]:return unknown("DYNAMIC_THIRD_TEST_UNVERIFIED")
    events=[third];shift=0.;known=third[3]
    if method=="channel":
        x,y=anchors[3:]
        opposite=l if zone.kind=="support" else h
        if not u<x<y<n or not all(j in _pivots(opposite,zone.kind,right) for j in (x,y)):
            return unknown("CHANNEL_OPPOSITE_ANCHORS_UNVERIFIED")
        xr,yr=reaction(x,zone.kind),reaction(y,zone.kind)
        if xr is None or yr is None:return unknown("CHANNEL_OPPOSITE_REACTION_UNVERIFIED")
        offsets=(opposite[x]-project(x),opposite[y]-project(y))
        if any(v<=0 if base_role=="support" else v>=0 for v in offsets) or abs(offsets[0]-offsets[1])>.25*min(atr[x-1],atr[y-1]):
            return unknown("CHANNEL_PARALLEL_OFFSET_UNVERIFIED")
        shift=sum(offsets)/2;events.extend((xr,yr));known=max(known,xr[3],yr[3])
    value=project(n-1)+shift
    if known!=zone.confirmed_idx or zone.created_idx!=known or not _close(value,zone.zone_lower) or not _close(value,zone.zone_upper):
        return unknown("DYNAMIC_PROJECTION_OR_AVAILABILITY_MISMATCH",known=known,value=value,events=events)
    expected_id=sha256((tf+"|"+zone.kind+"|"+method+"|"+repr(tuple(str(frame.index[j]) for j in anchors))).encode()).hexdigest()[:20]
    if zone.zone_id!=expected_id or zone.created_at!=frame.index[known] or zone.confirmed_at!=frame.index[known]:
        return unknown("DYNAMIC_RAW_ID_OR_KNOWLEDGE_TIME_MISMATCH",known=known,value=value,events=events)
    # Prove the actual base triple existed at its earliest third-test
    # recognition prefix, and channel opposite anchors at channel recognition.
    # This is a recheck of the generated triple/anchors, not a new formal
    # extra anchor spacing or trendline selection rule.
    bp=_pivots(seq[:third[3]+1],base_role,right)
    if (u,v,w) not in tuple(zip(bp,bp[1:],bp[2:])):
        return unknown("DYNAMIC_BASE_ORIGIN_PREFIX_ANCHORS_UNVERIFIED",known=known,value=value,events=events)
    if method=="channel" and not all(j in _pivots(opposite[:known+1],zone.kind,right) for j in (x,y)):
        return unknown("CHANNEL_ORIGIN_PREFIX_OPPOSITE_ANCHORS_UNVERIFIED",known=known,value=value,events=events)
    # Immutable recognition evidence: freeze anchor prices, projection at
    # original recognition, and each first reaction value measured only up
    # through its own availability. The old current-cutoff reaction ledger
    # remains separate (its maximum may legitimately grow over five bars).
    import json
    anchor_rows=[]
    for pos,j in enumerate(anchors):
        k=base_role if pos<3 else zone.kind
        series=l if k=="support" else h
        anchor_rows.append((k,j,str(frame.index[j]),float(series[j]),str(frame.index[j+right])))
    reaction_rows=[]
    for k,j,q,available,_,_ in events:
        p=l[j] if k=="support" else h[j]
        moves=[(h[m]-p if k=="support" else p-l[m])/atr[j-1] for m in range(j+1,available+1)]
        hit=next(m for m,v in enumerate(moves,j+1) if v>=.5)
        reaction_rows.append((k,j,q,hit,available,str(frame.index[available]),float(max([0.]+moves))))
    origin={"raw_zone_id":zone.zone_id,"method":method,"timeframe":tf,"role":zone.kind,
            "base_role":base_role,"base_recognition_at":str(frame.index[third[3]]),
            "market_recognition_at":str(frame.index[known]),"recognition_idx":known,
            "projected_boundary_at_recognition":float(project(known)+shift),
            "base_boundary_at_base_recognition":float(project(third[3])),
            "slope_per_period":float(slope),"parallel_offset":float(shift),
            "anchor_time_price_confirmations":tuple(anchor_rows),"causal_reactions_at_own_availability":tuple(reaction_rows),
            "origin_ohlc_prefix_sha256":sha256(json.dumps([(str(t),o[j],h[j],l[j],c[j]) for j,t in enumerate(frame.index[:known+1])],separators=(",",":"),allow_nan=False).encode()).hexdigest(),
            "actual_publication_verified":False,"formal_role_or_version_verified":False}
    origin["recognition_sha256"]=sha256(json.dumps(origin,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    # Dynamic conversion is deliberately not granted: a causal confirmed
    # opposite retest requires independent role semantics and a new version.
    def lifecycle(kind,boundary,start):
        path=[("ORIGIN_CONFIRMED",start,kind,float(boundary(start)))];pending=None;minor=False
        for j in range(start,n):
            b=boundary(j);a=atr[j-1] if j else None
            if not a:return "UNKNOWN",path
            if pending is None:
                crossing=c[j]<=b-.1*a if kind=="support" else c[j]>=b+.1*a
                if crossing:
                    pending=j;path.append(("BREAK",j,kind,float(b)))
                elif (c[j]<b if kind=="support" else c[j]>b):minor=True
                continue
            failure=c[j]>b if kind=="support" else c[j]<b
            if failure:
                path.append(("FAILED_BREAK",j,kind,float(b)));return "FAILED_BREAK",path
            touch=l[j]<=b<=h[j]
            recross=c[j]<b and c[j]<o[j] if kind=="support" else c[j]>b and c[j]>o[j]
            if touch and recross:
                path.append(("OPPOSITE_RETEST_CONFIRMED",j,"resistance" if kind=="support" else "support",float(b)))
                return "UNKNOWN_CONVERTED",path
        return ("CONVERSION_PENDING" if pending is not None else "UNKNOWN_MINOR_CROSS" if minor else "VALID"),path
    # A channel requires a currently valid underlying line, not merely a
    # valid opposing projected barrier. A converted base cannot certify it.
    audit_path=[]
    if method=="channel":
        base_status,base_path=lifecycle(base_role,project,third[3])
        audit_path.extend(("BASE_"+p[0],*p[1:]) for p in base_path)
        if base_status!="VALID":return unknown("CHANNEL_BASE_"+base_status,audit_path,known,value,events,origin)
    state,path=lifecycle(zone.kind,lambda j:project(j)+shift,known);audit_path.extend(path)
    if state!="VALID":return unknown("DYNAMIC_"+state,audit_path,known,value,events,origin)
    # Ch12.5 requires confirmed geometric anchors and an effective third
    # reaction; Ch12.1 already consolidates same-kind anchors <3 bars.
    # The Ch12.2/46 five-bar minimum is for counting independent tests,
    # not an added geometric-anchor condition. Channel opposite anchors
    # are distinct confirmed pivots with individually effective reactions.
    # Reviewer separately requires distinct exact source-event IDs for all
    # geometry reactions; independent member/scoring ledgers still enforce
    # >=5 bars between credited tests. This geometric ledger does not
    # itself create tests, ratings, or a role conversion.
    return DynamicRoleAudit("VERIFIED",zone.kind,known,value,tuple(audit_path),tuple(events),(),origin)

@dataclass(frozen=True)
class AuxiliaryRetestEvidenceAudit:
    """Immutable evidence versions and separate current observation states.

    An evidence version is NOT a renewed support/resistance zone version.
    §12.4/12.5 do not specify automatic restoration after a crossed origin
    or dynamic boundary. §13.2 requires confirmed conversion retest but
    does not define an auxiliary automatic restoration algorithm.
    """
    state:str
    method:str
    original_role:str|None
    original_zone_id:str
    original_confirmed_at:str|None
    as_of:str
    strict_original_cross_count:int
    latest_original_cross_at:str|None
    versions:tuple
    current_version_states:tuple
    role_eligibility_verified:bool=False
    reasons:tuple=()

def audit_auxiliary_post_cross_evidence(frame,finest,zone,method,*,as_of,instrument_id=None):
    """Discover causal new auxiliary retest evidence after a strict crossing.

    Saves immutable observations at the earliest exact availability: local
    pivot confirmation and >=.5 prior ATR reversal within five bars. The
    reaction magnitude is measured only through that availability, not
    later bars. Source event identity maps to a unique finest extremum.
    Later crosses affect current states, never earlier evidence payloads.
    No arbitrary expiry, no automatic auxiliary role or star promotion.
    """
    import json
    cut=pd.Timestamp(as_of)
    if cut.tzinfo is None:raise ValueError("aware as-of required")
    cut=cut.tz_convert("UTC");cutstr=str(cut);role=zone.kind
    def result(state,reason,known=None,crosses=(),versions=(),states=()):
        return AuxiliaryRetestEvidenceAudit(state,method,role,zone.zone_id,None if known is None else str(known),
            cutstr,len(crosses),None if not crosses else str(frame.index[crosses[-1]]),
            tuple(versions),tuple(states),False,tuple(reason))
    def valid_frame(x):
        return (isinstance(x,pd.DataFrame) and isinstance(x.index,pd.DatetimeIndex) and x.index.tz is not None
                and x.index.is_unique and x.index.is_monotonic_increasing and
                all(k in x for k in ("open","high","low","close","is_closed")))
    if not valid_frame(frame) or not valid_frame(finest):
        return result("UNKNOWN",("INVALID_RAW_CHRONOLOGY",))
    frame=frame.loc[:cut];finest=finest.loc[:cut]
    if len(frame)<20 or finest.empty or not frame.is_closed.isin([True,1]).all() or not finest.is_closed.isin([True,1]).all():
        return result("UNKNOWN",("INCOMPLETE_CLOSED_PREFIX",))
    for x in (frame,finest):
        if instrument_id is not None and ("instrument_id" not in x or not x.instrument_id.eq(instrument_id).all()):
            return result("UNKNOWN",("INSTRUMENT_IDENTITY_MISMATCH",))
        if "published_at" in x:
            try:
                if any(pd.Timestamp(p).tzinfo is None or pd.Timestamp(p)>i for i,p in zip(x.index,x.published_at)):
                    return result("UNKNOWN",("FUTURE_PUBLICATION",))
            except (ValueError,TypeError):return result("UNKNOWN",("PUBLICATION_TIME_INVALID",))
    if "source_id" in frame and "source_id" in finest and (frame.source_id.nunique()!=1 or finest.source_id.nunique()!=1 or frame.source_id.iloc[0]!=finest.source_id.iloc[0]):
        return result("UNKNOWN",("SOURCE_IDENTITY_MISMATCH",))
    if method not in ("impulse_origin","trendline","channel") or role not in ("support","resistance") or zone.timeframe not in ("MN","W1","D1","H4"):
        return result("UNKNOWN",("AUXILIARY_METHOD_OR_ROLE_INVALID",))
    try:
        o,h,l,c=(list(map(float,frame[k])) for k in ("open","high","low","close"))
        anchors=tuple(int(frame.index.get_loc(v)) for v in zone.anchor_dates)
    except (ValueError,TypeError,KeyError):return result("UNKNOWN",("INVALID_ORIGIN_ANCHORS",))
    n=len(c);right=1 if zone.timeframe=="MN" else 2
    if any(not all(math.isfinite(v) and v>0 for v in row) or row[2]>min(row[0],row[3]) or row[1]<max(row[0],row[3]) for row in zip(o,h,l,c)):
        return result("UNKNOWN",("RAW_OHLC_INVALID",))
    tr=[h[0]-l[0]]+[max(h[j]-l[j],abs(h[j]-c[j-1]),abs(l[j]-c[j-1])) for j in range(1,n)]
    atr=[None]*19+[math.fsum(tr[j-19:j+1])/20 for j in range(19,n)]
    if method=="impulse_origin":
        if len(anchors)!=1 or not atr[anchors[0]]:
            return result("UNKNOWN",("ORIGINAL_IMPULSE_ATR_UNVERIFIED",))
        i=anchors[0];direction=1 if role=="support" else -1;known=None
        for j in range(i+1,n):
            if direction*(c[j]-c[j-1])<=0:break
            if j-i>=3 and direction*(c[j]-c[i])>=1.5*atr[i]:known=j;break
        if known is None or known!=zone.confirmed_idx or known!=zone.created_idx or not _close(l[i],zone.zone_lower) or not _close(h[i],zone.zone_upper):
            return result("UNKNOWN",("ORIGINAL_IMPULSE_GEOMETRY_OR_AVAILABILITY_MISMATCH",))
        expected=sha256((zone.timeframe+"|"+role+"|impulse_origin|"+repr(tuple(str(frame.index[j]) for j in anchors))).encode()).hexdigest()[:20]
        if expected!=zone.zone_id:return result("UNKNOWN",("ORIGINAL_IMPULSE_ID_MISMATCH",))
        bounds=lambda j:(float(zone.zone_lower),float(zone.zone_upper))
    else:
        da=audit_dynamic_role(frame,zone,method)
        known=da.known_idx
        if known is None or da.projected_boundary is None or known!=zone.confirmed_idx or known!=zone.created_idx or not _close(da.projected_boundary,zone.zone_lower) or not _close(da.projected_boundary,zone.zone_upper):
            return result("UNKNOWN",("ORIGINAL_DYNAMIC_GEOMETRY_OR_AVAILABILITY_MISMATCH",))
        expected=sha256((zone.timeframe+"|"+role+"|"+method+"|"+repr(tuple(str(frame.index[j]) for j in anchors))).encode()).hexdigest()[:20]
        if expected!=zone.zone_id:return result("UNKNOWN",("ORIGINAL_DYNAMIC_ID_MISMATCH",))
        u,v,w=anchors[:3];base=role if method=="trendline" else "resistance" if role=="support" else "support"
        seq=l if base=="support" else h
        slope=(seq[v]-seq[u])/(v-u);project=lambda j:seq[u]+slope*(j-u)
        shift=0.
        if method=="channel":
            x,y=anchors[3:];opp=l if role=="support" else h
            shift=((opp[x]-project(x))+(opp[y]-project(y)))/2
        bounds=lambda j:(float(project(j)+shift),float(project(j)+shift))
    if zone.confirmed_at!=frame.index[known] or zone.created_at!=frame.index[known]:
        return result("UNKNOWN",("ORIGINAL_TIME_MISMATCH",))
    def adverse(j,k):
        lo,hi=bounds(j);return c[j]<lo if k=="support" else c[j]>hi
    crosses=[j for j in range(known,n) if adverse(j,role)]
    if not crosses:return result("NO_STRICT_ORIGINAL_CROSS",("NO_POST_CROSS_REVALIDATION_REQUIRED_OR_ESTABLISHED",),frame.index[known])
    def identity(i,k,price):
        left=frame.index[i-1];right_end=frame.index[i]
        part=finest.iloc[finest.index.searchsorted(left,side="right"):finest.index.searchsorted(right_end,side="right")]
        if part.empty or part.index[-1]!=right_end:return None
        actual=(part.open.iloc[0],part.high.max(),part.low.min(),part.close.iloc[-1]);required=(o[i],h[i],l[i],c[i])
        if tuple(map(float,actual))!=tuple(map(float,required)):return None
        series=part.low if k=="support" else part.high
        target=series.min() if k=="support" else series.max();matches=series[series==target]
        if target!=price or len(matches)!=1:return None
        event_at=pd.Timestamp(matches.index[0]).tz_convert("UTC")
        return sha256(f"{k}|{event_at.isoformat()}|{float(price).hex()}".encode()).hexdigest(),str(event_at)
    def sha(x):return sha256(json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    versions=[];states=[];ambiguous=0
    for side,seq in (("support",l),("resistance",h)):
        for i in range(crosses[0]+1,n-right):
            previous=[j for j in crosses if j<i]
            if not previous or not atr[i-1]:continue
            prior_cross=previous[-1];lo,hi=bounds(i);price=seq[i]
            near=lo<=price<=hi if method=="impulse_origin" else max(0.,lo-price,price-hi)<=.25*atr[i-1]
            if not near:continue
            end=min(n-1,i+5)
            moves=[(h[j]-price if side=="support" else price-l[j])/atr[i-1] for j in range(i+1,end+1)]
            hit=next((j for j,v in enumerate(moves,i+1) if v>=.5),None)
            if hit is None:continue
            confirmed=i+right;available=max(confirmed,hit)
            # The correct pivot must exist at the availability prefix, not
            # after later more-extreme-anchor consolidation.
            if i not in _pivots(seq[:available+1],side,right):continue
            eid=identity(i,side,price)
            if eid is None:ambiguous+=1;continue
            # Evidence is recorded only when actually available: no use of
            # later reaction maxima inside the full five-bar window.
            known_moves=moves[:available-i]
            if side==role and any(j>=i and j<=available for j in crosses):continue
            if adverse(available,side):continue
            value=max([0.]+known_moves)
            payload={"raw_zone_id":zone.zone_id,"method":method,"original_role":role,"test_role":side,
                "test_kind":"SAME_ROLE_RETEST_EVIDENCE" if side==role else "OPPOSITE_ROLE_RETEST_EVIDENCE",
                "anchor_at":str(frame.index[i]),"anchor_index":i,"pivot_confirmed_at":str(frame.index[confirmed]),
                "pivot_confirmed_index":confirmed,"effective_reaction_at":str(frame.index[hit]),"effective_reaction_index":hit,
                "available_at":str(frame.index[available]),"available_index":available,
                "last_observed_at":str(frame.index[available]),"reaction_atr_at_availability":float(value),
                "prior_original_cross_at":str(frame.index[prior_cross]),"prior_original_cross_index":prior_cross,
                "source_event_id":eid[0],"source_event_at":eid[1],
                "role_eligibility_verified":False}
            version_id=sha(payload)
            versions.append({**payload,"evidence_version_id":version_id})
            later=next((j for j in range(available+1,n) if adverse(j,side)),None)
            states.append({"evidence_version_id":version_id,"state":"RETEST_EVIDENCE_ONLY" if later is None else "SUPERSEDED_BY_LATER_ADVERSE_CLOSE",
                           "first_later_adverse_at":None if later is None else str(frame.index[later])})
    versions.sort(key=lambda v:(v["available_index"],v["anchor_index"],v["test_role"],v["evidence_version_id"]))
    state_by={v["evidence_version_id"]:v for v in states}
    states=[state_by[v["evidence_version_id"]] for v in versions]
    return result("EVIDENCE_VERSION_AVAILABLE" if versions else "NO_CONFIRMED_POST_CROSS_RETEST",
                  ("AUXILIARY_ROLE_REVALIDATION_NOT_AUTOMATICALLY_AUTHORIZED_BY_SPEC",)+(("AMBIGUOUS_FINEST_REACTION_ID",) if ambiguous else ()),
                  frame.index[known],crosses,versions,states)
