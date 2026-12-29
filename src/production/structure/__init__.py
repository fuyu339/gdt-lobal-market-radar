"""Production v4.2 chapters 10–16, close-time causal structure.

No data authority is inferred from syntax. Call with independently qualified
complete bars, exact timestamp boundaries and calendar evidence. This module
does not grant trading eligibility where required features remain unverified.
"""
from __future__ import annotations
from dataclasses import dataclass, replace
from itertools import combinations
import hashlib
import math
import numpy as np
import pandas as pd
from src.indicators import compute_indicators, _check_frame
from src.structure import confirmed_pivots

WEIGHTS = {"MN": .40, "W1": .35, "D1": .25, "H4": 0.0}
BLOCKED_AUXILIARY = ("trendline_channel_confirmation", "mechanical_gap_exclusion_without_corporate_actions",
                     "cross_period_nonoverlap_role_conversion_linkage", "full_cross_method_zone_clustering_and_version_registry",
                     "production_market_state_classification", "confirmed_impulse_retracement_exactness")
def _finite(x):
    return x is not None and math.isfinite(float(x))
def _ts(x):
    return pd.Timestamp(x)
def _utc(x):
    t = _ts(x)
    if t.tzinfo is None:
        raise ValueError("as-of and bar-end require timezone-aware timestamps")
    return t.tz_convert("UTC")
def _distance(low, high, price):
    return max(low-price, price-high, 0.)
def _overlap(a,b):
    w=min(a.zone_upper-a.zone_lower,b.zone_upper-b.zone_lower)
    return max(0.,min(a.zone_upper,b.zone_upper)-max(a.zone_lower,b.zone_lower))/w if w>0 else 0.

@dataclass(frozen=True)
class Reaction:
    anchor_at: object
    confirmed_at: object
    last_observed_at: object
    anchor_idx: int
    confirmed_idx: int
    available_idx: int | None
    reaction_atr: float | None
    state: str # CONFIRMED, TESTING, FAILED, UNKNOWN

@dataclass(frozen=True)
class ProductionZone:
    zone_id: str
    timeframe: str
    kind: str
    zone_lower: float
    zone_upper: float
    anchor_dates: tuple
    confirmed_at: object
    created_at: object
    confirmed_idx: int
    created_idx: int
    test_count: int
    reaction_atr: float | None
    zone_stars: float=1.
    zone_version: int=1
    role_status: str="VALID"
    active: bool=True
    parent_zone_id: str|None=None
    parent_stars: float|None=None
    evidence_types: tuple=("horizontal",)
    last_test_at: object|None=None
    reactions: tuple[Reaction,...]=()
    anchor_confirmation_dates: tuple=()
    unresolved: tuple=()
    first_recognized_at: object|None=None
    @property
    def role(self):
        return self.kind
    @property
    def star_level(self):
        return self.zone_stars
    @property
    def associated_mn_w1(self):
        return bool(self.active and self.role_status=="VALID" and
                    ((self.timeframe in ("MN","W1") and self.zone_stars>=3.5)
                     or (self.parent_zone_id and self.parent_stars is not None and self.parent_stars>=3.5)))
    @property
    def lower(self):
        return self.zone_lower
    @property
    def upper(self):
        return self.zone_upper
    def touches(self,low,high):
        return low<=self.zone_upper and high>=self.zone_lower

def basis_recency_key(zone):
    """§12.8: original qualifying basis clock, not projected observation.

    Dynamic and rolling density candidates carry their original recognition
    separately. Horizontal first recognition can precede required reaction
    availability, so its qualifying confirmation remains the key. No role
    eligibility or historical actual-availability assertion follows from this.
    """
    c=_utc(zone.confirmed_at)
    if zone.evidence_types[0] in ("trendline","channel","density") and zone.first_recognized_at is not None and "role_conversion" not in zone.evidence_types:
        first=_utc(zone.first_recognized_at)
        if first>_utc(zone.created_at) or first>c:raise ValueError("BASIS_RECOGNITION_AFTER_GEOMETRY_VERSION")
        c=first
    return c,zone.zone_id


def aggregate_completed_periods(daily, expected_sessions, as_of, timeframe, *, trade_timezone="UTC"):
    """Aggregate D1 only when explicitly provided calendar covers the period.

    expected_sessions must be the authoritative sessions list covering every
    candidate period; the first and current unfinished periods are withheld
    unless calendar boundaries can be proved. To protect against truncated
    calendar lists this function requires full period ends before as_of's date.
    Returns only complete periods; reasons for excluded periods in attrs.
    """
    if timeframe not in ("MN","W1"):
        raise ValueError("only MN and W1 aggregate from D1")
    if expected_sessions is None:
        raise ValueError("authoritative expected sessions are mandatory")
    _check_frame(daily)
    if "is_closed" not in daily or not daily.is_closed.isin([True,1]).all():
        raise ValueError("explicit completed daily bars required")
    cutoff=_utc(as_of)
    idx=pd.DatetimeIndex(daily.index)
    if idx.tz is None:
        raise ValueError("bar-end index must be timezone-aware")
    days=pd.to_datetime(daily["trade_date"]).dt.date if "trade_date" in daily else pd.Series(idx.tz_convert(trade_timezone).date,index=daily.index)
    cal=pd.DatetimeIndex(pd.to_datetime(list(expected_sessions))).normalize()
    if cal.empty or not cal.is_unique or not cal.is_monotonic_increasing:
        raise ValueError("calendar must be nonempty unique ordered dates")
    if days.duplicated().any():
        raise ValueError("duplicate source trade date")
    freq="M" if timeframe=="MN" else "W-SUN"
    codes=pd.PeriodIndex(pd.to_datetime(days),freq=freq)
    cp=cal.to_period(freq)
    results=[]; failures={}
    for p in codes.unique():
        f=daily.iloc[np.flatnonzero(codes==p)]
        # Calendar carries session dates, including the first/last period;
        # require actual period end elapsed (not just last observed D1).
        if p.end_time.date()>=cutoff.tz_convert(trade_timezone).date():
            failures[str(p)]="PERIOD_NOT_COMPLETE"; continue
        required=set(cal[cp==p].date)
        found=set(pd.to_datetime(days.iloc[np.flatnonzero(codes==p)]).dt.date)
        if not required or found!=required or any(_utc(x)>cutoff for x in f.index):
            failures[str(p)]="MISSING_EXPECTED_SESSION_OR_TIME"; continue
        results.append({"bar_end":f.index[-1],"trade_date":max(found),"open":f.open.iloc[0],
                        "high":f.high.max(),"low":f.low.min(),"close":f.close.iloc[-1],"is_closed":True})
    cols=["trade_date","open","high","low","close","is_closed"]
    out=pd.DataFrame(results).set_index("bar_end") if results else pd.DataFrame(columns=cols,index=pd.DatetimeIndex([],tz="UTC",name="bar_end"))
    out.attrs["excluded_periods"]=failures
    out.attrs["calendar_contract"]="caller must verify authoritative schedule covers each period"
    return out

def production_pivots(frame,timeframe):
    """Strict pivot with plateau policy and same-kind <3-bar consolidation."""
    if timeframe not in WEIGHTS: raise ValueError("unknown timeframe")
    n=1 if timeframe=="MN" else 2
    selected=[]
    for p in confirmed_pivots(frame,n,n):
        prior=next((k for k in range(len(selected)-1,-1,-1) if selected[k].kind==p.kind),None)
        if prior is not None and p.anchor_idx-selected[prior].anchor_idx<3:
            old=selected[prior]
            if (p.price<old.price if p.kind=="support" else p.price>old.price):
                selected.pop(prior); selected.append(p)
        else: selected.append(p)
    return sorted(selected,key=lambda p:(p.anchor_idx,p.kind))

def _reaction(frame, indicators,p):
    i=p.anchor_idx; last=min(len(frame)-1,i+5)
    atr=indicators.atr20_prev.iloc[i]
    if not _finite(atr) or atr<=0: return Reaction(p.anchor_date,p.confirmed_at,frame.index[last],i,p.confirmed_idx,None,None,"UNKNOWN")
    series=frame.high if p.kind=="support" else frame.low
    strengths=[(float(series.iloc[j])-p.price)/atr if p.kind=="support" else (p.price-float(series.iloc[j]))/atr for j in range(i+1,last+1)]
    threshold=next((j for j,x in enumerate(strengths,start=i+1) if x>=.5),None)
    magnitude=max([0.]+strengths)
    state="CONFIRMED" if threshold is not None else ("FAILED" if last>=i+5 else "TESTING")
    return Reaction(p.anchor_date,p.confirmed_at,frame.index[last],i,p.confirmed_idx,
                    max(p.confirmed_idx,threshold) if threshold is not None else None,magnitude,state)

def _id(tf,kind,anchor_dates,method):
    return hashlib.sha256((tf+"|"+kind+"|"+method+"|"+repr(tuple(map(str,anchor_dates)))).encode()).hexdigest()[:20]

def _local_stars(tf,count,kind="horizontal"):
    if kind!="horizontal": return 2.
    if tf=="MN": return 4. if count>=3 else 3.5 if count>=1 else 1.
    if tf=="W1": return 4. if count>=3 else 3.5 if count>=2 else 3. if count>=1 else 1.
    return 3. if count>=2 else 1.

def _role_arrays(frame,indicators):
    """Same prefix arrays shared by all zones; never extends past supplied frame."""
    return tuple(frame[k].to_numpy(dtype=float,copy=False) for k in ("open","high","low","close"))+(indicators.atr20_prev.to_numpy(dtype=float,copy=False),)

def _process_role(frame,indicators,z,*,_arrays=None,_all_reactions=None):
    """Exact first-transition scan on arrays rather than per-zone pandas rows.

    Breakouts are vector searched only in the supplied causal prefix. The first
    eligible subsequent event preserves the original failure/retest/expiry
    precedence; the triggering bar itself cannot confirm its own retest.
    """
    original=z.kind
    reaction_side=original
    # Retain the entire original reaction ledger until the actual first
    # transition. Truncating the final prefix's latest five prematurely can
    # erase an older reaction that was known at a historical breakout.
    ledger=tuple(z.reactions if _all_reactions is None else _all_reactions)
    opens,highs,lows,closes,atrs=_arrays if _arrays is not None else _role_arrays(frame,indicators)
    valid=np.isfinite(atrs)&(atrs>0); n=len(frame); i=z.confirmed_idx
    while i<n:
        c=closes[i:]; a=atrs[i:]
        with np.errstate(invalid="ignore"):
            breakout_mask=valid[i:] & ((c>=z.zone_upper+.1*a) if original=="resistance" else (c<=z.zone_lower-.1*a) if original=="support" else False)
        hits=np.flatnonzero(breakout_mask)
        if not len(hits):return z
        breakout=i+int(hits[0])
        historical=[]
        for r in ledger:
            if r.available_idx is None or r.available_idx>breakout:continue
            # A reaction threshold confirmed earlier does not make its later
            # 5-bar maximum knowable at the historical break. Freeze the
            # magnitude and observation timestamp to this decision.
            if (_all_reactions is not None and 0<=r.anchor_idx<n and
                    _utc(r.last_observed_at)>_utc(frame.index[breakout])):
                j=r.anchor_idx;end=min(breakout,j+5)
                if not valid[j] or end<=j:continue
                values=(highs[j+1:end+1]-lows[j])/atrs[j] if reaction_side=="support" else (highs[j]-lows[j+1:end+1])/atrs[j]
                r=replace(r,last_observed_at=frame.index[end],reaction_atr=float(max(0.,float(np.max(values)))))
            historical.append(r)
        ledger=tuple(historical)
        z=replace(z,active=False,role_status="CONVERSION_PENDING",
            test_count=len(ledger),
            reactions=ledger[-5:],reaction_atr=max((r.reaction_atr for r in ledger if r.reaction_atr is not None),default=None),
            last_test_at=ledger[-1].anchor_at if ledger else None,
            zone_stars=max(1,_local_stars(z.timeframe,len(ledger))-.5),zone_version=z.zone_version+1)
        i=breakout+1
        while i<n:
            if not valid[i]:
                i+=1;continue
            close=closes[i]
            if (original=="resistance" and close<z.zone_lower) or (original=="support" and close>z.zone_upper):
                return replace(z,active=False,role_status="FAILED_BREAK",zone_version=z.zone_version+1)
            if z.touches(lows[i],highs[i]) and ((original=="resistance" and close>z.zone_upper and close>opens[i]) or (original=="support" and close<z.zone_lower and close<opens[i])):
                original="support" if original=="resistance" else "resistance"
                z=replace(z,kind=original,role_status="VALID",active=True,zone_stars=_local_stars(z.timeframe,z.test_count),
                    zone_version=z.zone_version+1,confirmed_idx=i,confirmed_at=frame.index[i],created_idx=i,created_at=frame.index[i],
                    evidence_types=tuple(dict.fromkeys(z.evidence_types+("role_conversion",))))
                i+=1;break
            if i-breakout>=6:return replace(z,active=False,role_status="CONVERSION_EXPIRED",zone_version=z.zone_version+1)
            i+=1
        else:return z
    return z

def _horizontal(frame, tf, ind, pivots, *, full_reaction_sink=None):
    """Generate immutable qualifying pair candidates at first availability.

    Geometry anchored at the first close both pivots and reactions become
    available; no current-price ATR retrospective redraw. A candidate may
    remain TESTING, never be a formal valid region.
    """
    from bisect import bisect_left,bisect_right
    from itertools import chain
    reactions={p:_reaction(frame,ind,p) for p in pivots}
    atrs=ind.atr20.to_numpy(dtype=float,copy=False)
    role_arrays=_role_arrays(frame,ind)
    zones=[]
    for kind in ("support","resistance"):
        group=[p for p in pivots if p.kind==kind]
        # Preserve original combinations order and exact follow-on anchor order.
        # Price-sorted lookup avoids rescanning unrelated pivots for every zone.
        eligible=sorted((p for p in group if reactions[p].state=="CONFIRMED"),key=lambda p:p.price)
        prices_sorted=[p.price for p in eligible]
        # A pair can qualify only when anchor distance, causal ATR and
        # price distance pass. Vectorize this necessary prefilter in original
        # combinations order; downstream checks are retained unchanged.
        anchor_idx=np.array([p.anchor_idx for p in group],dtype=int)
        confirm_idx=np.array([reactions[p].confirmed_idx for p in group],dtype=int)
        group_prices=np.array([p.price for p in group],dtype=float)
        not_failed=np.array([reactions[p].state!="FAILED" for p in group],dtype=bool)
        def pairs():
            for j,p in enumerate(group[:-1]):
                if not not_failed[j]:continue
                k=j+1
                a=atrs[np.maximum(confirm_idx[j],confirm_idx[k:])]
                ok=not_failed[k:] & (anchor_idx[k:]-anchor_idx[j]>=5) & np.isfinite(a) & (a>0)
                with np.errstate(invalid="ignore"):
                    ok &= np.abs(group_prices[k:]-group_prices[j])<=.5*a
                for offset in np.flatnonzero(ok):yield (p,group[k+int(offset)])
        sets=chain(pairs(),((p,) for p in group)) if tf in ("MN","W1") else pairs()
        for pp in sets:
            if len(pp)==2 and pp[1].anchor_idx-pp[0].anchor_idx<5: continue
            rr=tuple(reactions[p] for p in pp)
            if any(r.state=="FAILED" for r in rr): continue
            created=max(r.confirmed_idx for r in rr)
            atr=atrs[created]
            if not _finite(atr) or atr<=0: continue
            prices=[p.price for p in pp]
            if max(prices)-min(prices)>.5*atr: continue
            lower=min(prices)-.1*atr; upper=max(prices)+.1*atr
            if upper-lower>atr: continue
            confirmed=all(r.state=="CONFIRMED" for r in rr)
            c=max(r.available_idx if r.available_idx is not None else r.confirmed_idx for r in rr)
            more=[]
            selected=sorted(eligible[bisect_left(prices_sorted,lower):bisect_right(prices_sorted,upper)],key=lambda p:p.anchor_idx)
            for p in selected:
                if p.anchor_idx<=pp[-1].anchor_idx:continue
                r=reactions[p]
                if p.anchor_idx-(more[-1].anchor_idx if more else pp[-1].anchor_idx)<5:continue
                more.append(r)
            valid_rr=tuple(r for r in rr if r.state=="CONFIRMED")+tuple(more)
            anchors=tuple(p.anchor_date for p in pp)
            count=len(valid_rr)
            reaction=max((r.reaction_atr for r in valid_rr if r.reaction_atr is not None),default=None)
            z=ProductionZone(_id(tf,kind,anchors,"horizontal"),tf,kind,lower,upper,anchors,frame.index[c],frame.index[created],
              c,created,count,reaction,_local_stars(tf,count),zone_version=2 if confirmed and c>created else 1,role_status="VALID" if confirmed else "TESTING",
              active=confirmed,last_test_at=valid_rr[-1].anchor_at if valid_rr else None,reactions=valid_rr[-5:],
              anchor_confirmation_dates=tuple(p.confirmed_at for p in pp),first_recognized_at=frame.index[created])
            final=_process_role(frame,ind,z,_arrays=role_arrays,_all_reactions=valid_rr) if z.active else z
            zones.append(final)
            # Only unchanged original current valid role is eligible for the
            # automatic candidate pool. Transport its complete causal ledger
            # separately from the five-display-row dataclass.
            if full_reaction_sink is not None and final.active and final.role_status=="VALID" and "role_conversion" not in final.evidence_types:
                full_reaction_sink[final.zone_id]=valid_rr

    return zones

def _auxiliary(frame,tf,ind,pivots,primary):
    """Observable candidates only: no synthetic tests or formal stars."""
    result=[]
    # Same confirmed pivot can participate in many independent channel checks.
    # Pure prefix-local reaction result is immutable and reused, not backdated.
    reaction_cache={}
    def cached_reaction(p):
        if p not in reaction_cache:reaction_cache[p]=_reaction(frame,ind,p)
        return reaction_cache[p]
    atr=ind.atr20.iloc[-1]
    if not _finite(atr) or atr<=0: return result
    i=len(frame)-1
    def add(method,lo,hi,dates,at,kind="unknown",unresolved=(),identity_method=None):
        if hi<lo:return
        result.append(ProductionZone(_id(tf,kind,dates,identity_method or method),tf,kind,float(lo),float(hi),tuple(dates),frame.index[at],frame.index[at],at,at,0,None,2.,
           role_status="AUXILIARY_CANDIDATE",active=False,evidence_types=(method,),unresolved=unresolved))
    if len(frame)>=20:
        close=frame.close.iloc[-20:].to_numpy(float); width=.25*atr
        # Bin anchored on fixed price grid; enumerate contiguous occupied bins.
        binids=np.floor(close/width).astype(int)
        for lowbin in sorted(set(binids)):
            hits=np.flatnonzero((binids>=lowbin)&(binids<=lowbin+3))
            if len(hits)<6: continue
            distinct=sorted(set(binids[hits]))
            if distinct!=list(range(distinct[0],distinct[-1]+1)):continue
            add("density",distinct[0]*width,(distinct[-1]+1)*width,tuple(frame.index[-20:][hits]),i)
    if len(frame)>=4:
        # Record raw threshold-candidate geometry at the first qualifying
        # three-or-more-step displacement. This clock is NOT §12.4 completed
        # impulse or role availability. Formal completion stays unresolved.
        c=frame.close.to_numpy(float); dif=np.diff(c)
        start=0; direction=0; emitted=False
        for j,change in enumerate(dif):
            new=int(np.sign(change))
            if new==0 or new!=direction:
                direction=new; start=j; emitted=False
            origin=start
            base=ind.atr20_prev.iloc[origin+1]
            if not direction or emitted or j-start+1<3 or not _finite(base) or base<=0: continue
            if abs(c[j+1]-c[origin])>=1.5*base:
                r=frame.iloc[origin]
                add("impulse_origin",r.low,r.high,(frame.index[origin],),j+1,"support" if direction>0 else "resistance")
                emitted=True
    # Trendline candidates require two confirmed same-type anchors, a
    # separately confirmed third test near their projected line and an
    # effective reaction. Keep only auxiliary evidence: dynamic version
    # registry and channel verification aren't yet formal.
    for kind in ("support","resistance"):
        pp=[p for p in pivots if p.kind==kind]
        for a,b,c in zip(pp,pp[1:],pp[2:]):
            if b.anchor_idx<=a.anchor_idx:continue
            slope=(b.price-a.price)/(b.anchor_idx-a.anchor_idx)
            expected=a.price+slope*(c.anchor_idx-a.anchor_idx)
            c_atr=ind.atr20_prev.iloc[c.anchor_idx]
            reaction=cached_reaction(c)
            if not _finite(c_atr) or c_atr<=0 or reaction.state!="CONFIRMED" or abs(c.price-expected)>.25*c_atr: continue
            line=a.price+slope*(i-a.anchor_idx)
            add("trendline",line,line,(a.anchor_date,b.anchor_date,c.anchor_date),reaction.available_idx,kind,
                ("dynamic_line_geometry_unverified_for_frozen_order",))
            # Opposite confirmed anchors must independently react near one
            # parallel offset. Offset tolerance is a documented candidate
            # interpretation (not a formal approval).
            opposite=[x for x in pivots if x.kind!=kind and x.anchor_idx>a.anchor_idx]
            good=[]
            for x in opposite:
                xr=cached_reaction(x); xa=ind.atr20_prev.iloc[x.anchor_idx]
                if xr.state=="CONFIRMED" and _finite(xa) and xa>0:
                    offset=x.price-(a.price+slope*(x.anchor_idx-a.anchor_idx))
                    if (kind=="support" and offset>0) or (kind=="resistance" and offset<0):
                        good.append((x,offset,xa,xr))
            for (x,offset,xa,xr),(y,other,ya,yr) in zip(good,good[1:]):
                if abs(offset-other)<=.25*min(xa,ya):
                    parallel=line+(offset+other)/2
                    add("channel",parallel,parallel,(a.anchor_date,b.anchor_date,c.anchor_date,x.anchor_date,y.anchor_date),
                        max(reaction.available_idx,xr.available_idx,yr.available_idx),
                        "resistance" if kind=="support" else "support",("parallel_channel_candidate_only",))
                    break
    lows=frame.low.to_numpy(float);highs=frame.high.to_numpy(float);prev_atr=ind.atr20_prev.to_numpy(float)
    for j in range(1,len(frame)):
        a=prev_atr[j]
        if not _finite(a) or a<=0:continue
        if lows[j]-highs[j-1]>=.5*a:
            add("gap",highs[j-1],lows[j],(frame.index[j-1],frame.index[j]),j,"support",
                ("mechanical_gap_not_verified",))
        elif lows[j-1]-highs[j]>=.5*a:
            add("gap",highs[j],lows[j-1],(frame.index[j-1],frame.index[j]),j,"resistance",
                ("mechanical_gap_not_verified",))
    # Fibonacci projections only as nearby auxiliary evidence of an established region.
    if len(pivots)>=2:
        a,b=pivots[-2:]
        if a.kind!=b.kind:
            for ratio in (.382,.5,.618,.786):
                p=b.price+(a.price-b.price)*ratio
                if any(z.active and _distance(z.zone_lower,z.zone_upper,p)<=.25*atr for z in primary):
                    add("fibonacci",p,p,(a.anchor_date,b.anchor_date),max(a.confirmed_idx,b.confirmed_idx),identity_method=f"fibonacci:{int(round(ratio*1000))}")
    return result

def direction_and_R(frame,pivots,ind):
    highs=[p for p in pivots if p.kind=="resistance"]; lows=[p for p in pivots if p.kind=="support"]
    direction="UNKNOWN" if frame.empty else "UNCLEAR"
    R_structure=None; U=D=None; structure_direction="UNCLEAR"
    if min(len(highs),len(lows))>=2:
        h=[p.price for p in highs[-2:]]; l=[p.price for p in lows[-2:]]
        direction="UP" if h[1]>h[0] and l[1]>l[0] else "DOWN" if h[1]<h[0] and l[1]<l[0] else "RANGE_OR_TRANSITION"
    if min(len(highs),len(lows))>=3:
        changes=np.concatenate((np.diff([p.price for p in highs[-3:]]),np.diff([p.price for p in lows[-3:]])))
        U=int(sum(changes>0)*25); D=int(sum(changes<0)*25); R_structure=max(U,D)
        structure_direction="UP" if U>=75 and U>D else "DOWN" if D>=75 and D>U else "UNCLEAR"
    atr=ind.atr20.iloc[-1] if len(ind) else np.nan
    R_slope=None; k=None
    if len(frame)>=20 and _finite(atr) and atr>0:
        slope=float(np.polyfit(np.arange(20),frame.close.iloc[-20:].to_numpy(float),1)[0])
        k=abs(slope)*20/atr
        R_slope=100 if k>=2 else 85 if k>=1.5 else 70 if k>=1 else 50 if k>=.5 else 30 if k>=.25 else 15
    # Last confirmed alternating pivot leg and subsequent move from end.
    R_retracement=None; ratio=None; note="UNKNOWN"
    if len(frame)>=20:
        R_retracement=50.; note="NO_IDENTIFIABLE_CONFIRMED_RETRACEMENT"
        if len(pivots)>=2:
            a,b=pivots[-2:]; move=abs(b.price-a.price)
            if a.kind!=b.kind and move>0 and b.anchor_idx<len(frame)-1:
                subsequent=frame.iloc[b.anchor_idx+1:]
                reversal=(b.price-float(subsequent.low.min()) if b.kind=="resistance" else float(subsequent.high.max())-b.price)
                ratio=max(0.,reversal)/move; note="MEASURED_CONFIRMED_PIVOT_LEG_PROVISIONAL"
                R_retracement=100 if ratio<=.382 else 80 if ratio<=.5 else 60 if ratio<=.618 else 30 if ratio<=.786 else 0
    score=None if None in (R_structure,R_slope,R_retracement) else .4*R_structure+.3*R_slope+.3*R_retracement
    state="T-UP" if structure_direction=="UP" and direction=="UP" else "T-DOWN" if structure_direction=="DOWN" and direction=="DOWN" else "TRANSITION" if direction=="RANGE_OR_TRANSITION" else "UNCLEAR"
    return {"direction":direction,"structure_direction":structure_direction,"market_state":state,"R":score,
            "R_structure":R_structure,"U":U,"D":D,"R_slope":R_slope,"slope_k":k,
            "R_retracement":R_retracement,"retracement_ratio":ratio,"retracement_note":note}

def period_snapshot(frame,timeframe):
    _check_frame(frame)
    if not frame.empty and ("is_closed" not in frame or not frame.is_closed.isin([True,1]).all()):
        raise ValueError("explicit complete bars required")
    ind=compute_indicators(frame)
    pivots=production_pivots(frame,timeframe)
    primary=_horizontal(frame,timeframe,ind,pivots) if len(frame) else []
    auxiliary=_auxiliary(frame,timeframe,ind,pivots,primary) if len(frame) else []
    summary=direction_and_R(frame,pivots,ind)
    last=lambda col: float(ind[col].iloc[-1]) if len(ind) and _finite(ind[col].iloc[-1]) else None
    return {**summary,"status":"PARTIAL" if len(frame) else "BLOCKED","timeframe":timeframe,
            "zones":tuple(primary+auxiliary),"pivots":tuple(pivots),"atr20":last("atr20"),"atr14":last("atr14"),
            "adx":last("adx"),"plus_di":last("plus_di"),"minus_di":last("minus_di"),
            "current_price":float(frame.close.iloc[-1]) if len(frame) else None,
            "as_of":frame.index[-1] if len(frame) else None,"unresolved":BLOCKED_AUXILIARY}

def _independent_month_buckets(zones):
    """Conservative dedup of MN and W1 reactions in same calendar month.

    Precise reaction identity across granularities cannot be inferred from
    raw pivot timestamps alone. One bucket per calendar month is a lower bound.
    """
    per={}
    for z in zones:
        for r in z.reactions:
            key=(_ts(r.anchor_at).year,_ts(r.anchor_at).month)
            if key not in per or (r.reaction_atr or 0)>(per[key].reaction_atr or 0):
                per[key]=r
    return list(per.values())

def _crossperiod(zones, w_atr, as_of):
    result={t:list(zs) for t,zs in zones.items()}
    mn=[z for z in zones.get("MN",()) if z.active and z.role_status=="VALID"]
    w=[z for z in zones.get("W1",()) if z.active and z.role_status=="VALID"]
    upgrades={}
    for m in mn:
        for q in w:
            if m.kind!=q.kind:continue
            overlap=_overlap(m,q)
            independent=_independent_month_buckets((m,q))
            n=len(independent)
            cutoff=_ts(as_of)-pd.DateOffset(months=12)
            strong=any(_ts(r.anchor_at)>=cutoff and (r.reaction_atr or 0)>=1.5 for r in independent)
            both_valid=m.test_count>=1 and q.test_count>=1
            rating=5. if overlap>=.5 and n>=3 and strong else 4.5 if overlap>=.5 and n>=2 else 0.
            gap=max(0.,m.zone_lower-q.zone_upper,q.zone_lower-m.zone_upper)
            if rating==0 and _finite(w_atr) and gap<=w_atr and both_valid: rating=4.
            for z in (m,q):
                upgrades[z.zone_id]=max(upgrades.get(z.zone_id,z.zone_stars),rating,z.zone_stars)
    for t in ("MN","W1"):
        result[t]=[replace(z,zone_stars=upgrades.get(z.zone_id,z.zone_stars)) for z in result.get(t,())]
    parents=[z for t in ("MN","W1") for z in result[t] if z.active and z.role_status=="VALID" and z.zone_stars>=3.5]
    for t in ("D1","H4"):
        local=[]
        for z in result.get(t,()):
            matches=[p for p in parents if p.kind==z.kind and _overlap(z,p)>0]
            if matches and z.active:
                p=max(matches,key=lambda p:(p.zone_stars,_overlap(z,p),p.test_count,p.zone_id))
                z=replace(z,parent_zone_id=p.zone_id,parent_stars=p.zone_stars)
            local.append(z)
        result[t]=local
    return {t:tuple(zs) for t,zs in result.items()}

def position_C(z,price,atr,*,is_yield=False):
    if z is None:return {"C":0,"distance":None,"distance_pct":None,"distance_atr":None,"distance_bp":None}
    if not _finite(price):return {"C":None,"distance":None,"distance_pct":None,"distance_atr":None,"distance_bp":None}
    d=_distance(z.zone_lower,z.zone_upper,price)
    ratio=d/atr if _finite(atr) and atr>0 else None
    c=None if ratio is None else 100 if ratio<=.5 else 85 if ratio<=1 else 70 if ratio<=2 else 55 if ratio<=3 else 35 if ratio<=5 else 15
    return {"C":c,"distance":d,"distance_pct":None if price==0 or is_yield else d/abs(price)*100,"distance_atr":ratio,
            "distance_bp":d*100 if is_yield else None} # yield series percentage point units
def position_T(zone,frame):
    if zone is None:return None
    if not len(frame) or zone.last_test_at is None or zone.reaction_atr is None or not zone.evidence_types or zone.test_count<1:return None
    origin=_ts(zone.first_recognized_at or zone.created_at)
    age=40 if _ts(frame.index[-1])<origin+pd.DateOffset(months=3) else 60 if _ts(frame.index[-1])<origin+pd.DateOffset(months=6) else 80 if _ts(frame.index[-1])<origin+pd.DateOffset(months=12) else 100
    count=40 if zone.test_count==1 else 70 if zone.test_count==2 else 90 if zone.test_count==3 else 100
    reaction=30 if zone.reaction_atr<.5 else 60 if zone.reaction_atr<1 else 80 if zone.reaction_atr<1.5 else 100
    bars=sum(_ts(x)>_ts(zone.last_test_at) for x in frame.index)
    freshness=100 if bars<=5 else 80 if bars<=10 else 60 if bars<=20 else 40
    n=len(set(zone.evidence_types)); methods=40 if n==1 else 70 if n==2 else 100
    return (count+age+reaction+freshness+methods)/5

def attention_score(periods,zones,frames,*,is_yield=False):
    scores={}; nearest={}
    for t,w in WEIGHTS.items():
        if not w:continue
        p=periods[t]; price=p["current_price"]
        active=[z for z in zones[t] if z.active and z.role_status=="VALID"]
        z=min(active,key=lambda z:(_distance(z.zone_lower,z.zone_upper,price),-z.zone_stars,-z.test_count,z.zone_id)) if active and _finite(price) else None
        nearest[t]=z
        c=position_C(z,price,p["atr20"],is_yield=is_yield)
        T=position_T(z,frames[t]) if z else None; R=p["R"]
        S=None if None in (c["C"],T,R) else .4*c["C"]+.3*T+.3*R
        scores[t]={**c,"T":T,"R":R,"S":S,"zone_id":z.zone_id if z else None}
    m,w,d=[nearest[t] for t in ("MN","W1","D1")]
    bonus=8 if m and w and d and m.kind==w.kind==d.kind and _overlap(m,w)>=.5 and _overlap(m,d)>=.5 and _overlap(w,d)>=.5 else 5 if m and w and m.kind==w.kind and _overlap(m,w)>=.5 else 0
    value=None if any(x["S"] is None for x in scores.values()) else min(100.,sum(WEIGHTS[t]*x["S"] for t,x in scores.items())+bonus)
    divergence={periods["MN"]["direction"],periods["W1"]["direction"]}=={"UP","DOWN"}
    if divergence and value is not None:value=min(value,64.)
    level=None if value is None else "一级关注" if value>=80 else "二级关注" if value>=65 else "三级关注" if value>=50 else "常规扫描"
    return {"score":value,"level":level,"period_scores":scores,"confluence_bonus":bonus,"mn_w1_divergence":divergence,
            "status":"PARTIAL" if value is not None else "BLOCKED"}

def build_market_snapshot(frames,as_of=None,asset_class="FX",data_qualified=False,*,execution_tf="D1",ongoing_event=False):
    """Build prior/current close snapshot without granting formal qualification.

    as_of must be aware; each supplied frame indexed by actual bar-end time
    must be aware and is sliced at that instant before all calculations.
    data_qualified must be explicit; never infer from parsed bars alone.
    """
    if as_of is None: raise ValueError("explicit as_of required")
    cutoff=_utc(as_of)
    used={}
    for t in WEIGHTS:
        f=frames.get(t)
        if f is None: f=pd.DataFrame(columns=["open","high","low","close","is_closed"],index=pd.DatetimeIndex([],tz="UTC"))
        idx=pd.DatetimeIndex(f.index)
        if idx.tz is None: raise ValueError(f"{t} must use timezone-aware actual bar-end")
        used[t]=f.loc[idx.tz_convert("UTC")<=cutoff]
    periods={t:period_snapshot(f,t) for t,f in used.items()}
    zones=_crossperiod({t:p["zones"] for t,p in periods.items()},periods["W1"]["atr20"],cutoff)
    at=attention_score(periods,zones,used,is_yield=asset_class.upper() in {"YIELD","TREASURY_YIELD"})
    p=periods[execution_tf]; price=p["current_price"]; atr=p["atr20"]
    parents=[z for t in ("MN","W1") for z in zones[t] if z.associated_mn_w1]
    close_enough=[]
    if _finite(price):
        for z in parents:
            d=position_C(z,price,atr,is_yield=asset_class.upper() in {"YIELD","TREASURY_YIELD"})
            f=used[execution_tf]
            touched=bool(len(f) and z.touches(f.low.iloc[-1],f.high.iloc[-1]))
            if (d["distance_pct"] is not None and d["distance_pct"]<=5) or (d["distance_atr"] is not None and d["distance_atr"]<=3) or touched:
                close_enough.append(z.zone_id)
    screen_reason="DATA_QUALITY_NOT_VERIFIED" if not data_qualified else "NO_QUALIFYING_PARENT" if not parents else "PRICE_NOT_NEAR_ZONE" if not close_enough else "STRUCTURE_AUXILIARY_UNVERIFIED"
    return {"status":"PARTIAL" if data_qualified else "BLOCKED","periods":periods,"zones":zones,"attention":at,
            "screen_eligible":False,"screen_reason":screen_reason,"screen_candidate":bool(data_qualified and close_enough),
            "candidate_parent_zones":close_enough,"track_ongoing_event":ongoing_event,
            "as_of":cutoff,"unresolved":BLOCKED_AUXILIARY}

def cluster_price_candidates(candidates,atr):
    """Deterministic same-period, same-role candidate-cluster geometry.

    Geometry only, no rating/validity/version claims. A caller must supply
    a persistent first-recognition registry before admitting a merged zone
    to live use. Do not mix timeframes or roles. Return disjoint tuples of
    candidates; any single constituent over 1 ATR is explicitly rejected.
    """
    if not _finite(atr) or atr<=0:
        raise ValueError("finite positive ATR required")
    from .geometry_width import represented_span_within
    grouped={}
    rejected=[]
    key=lambda z:((z.zone_lower+z.zone_upper)/2,z.zone_lower,z.zone_upper,z.zone_id)
    for z in candidates:
        if not represented_span_within(z.zone_lower,z.zone_upper,atr):
            rejected.append(z)
        else:
            grouped.setdefault((z.timeframe,z.kind),[]).append(z)
    clusters=[]
    def recurse(group):
        if represented_span_within(min(z.zone_lower for z in group),max(z.zone_upper for z in group),atr):
            return [tuple(group)]
        # sorted by ascending representative price; largest gap first, ties
        # naturally choose the lowest interval (first index).
        gaps=[key(b)[0]-key(a)[0] for a,b in zip(group,group[1:])]
        index=max(range(len(gaps)),key=gaps.__getitem__)+1
        return recurse(group[:index])+recurse(group[index:])
    for _,zs in sorted(grouped.items()):
        ordered=sorted(zs,key=key)
        contiguous=[ordered[0]]
        for item in ordered[1:]:
            if key(item)[0]-key(contiguous[-1])[0] <= .5*atr:
                contiguous.append(item)
            else:
                clusters.extend(recurse(contiguous)); contiguous=[item]
        clusters.extend(recurse(contiguous))
    # Optional same-role overlap merge when >= 50% of narrower geometry
    # and full resulting span <=1 ATR. Re-run until no further merges.
    changed=True
    while changed:
        changed=False
        for i,a in enumerate(clusters):
            if changed:break
            for j in range(i+1,len(clusters)):
                b=clusters[j]
                if (a[0].timeframe,a[0].kind)!=(b[0].timeframe,b[0].kind):continue
                al,au=min(z.zone_lower for z in a),max(z.zone_upper for z in a)
                bl,bu=min(z.zone_lower for z in b),max(z.zone_upper for z in b)
                narrow=min(au-al,bu-bl)
                if narrow>0 and max(0.,min(au,bu)-max(al,bl))/narrow>=.5 and represented_span_within(min(al,bl),max(au,bu),atr):
                    clusters[i]=tuple(sorted(a+b,key=key));clusters.pop(j);changed=True;break
    return {"clusters":tuple(clusters),"rejected":tuple(rejected),
            "status":"CANDIDATE_GEOMETRY_ONLY","unresolved":"persistent_first_recognition_registry_and_independent_evidence_score"}

@dataclass(frozen=True)
class ClusterVersion:
    """Versioned geometry record, NOT a strategy-qualified production zone."""
    zone_id: str
    timeframe: str
    kind: str
    zone_lower: float
    zone_upper: float
    constituent_ids: tuple[str,...]
    evidence_ids: tuple[str,...]
    method_candidates: tuple[str,...]
    independent_test_lower_bound: int
    first_recognized_at: str
    version_created_at: str
    observed_at: str
    zone_version: int=1
    status: str="CANDIDATE_ONLY"


def record_cluster_versions(clustering, as_of, previous=None):
    """Write-free deterministic merged geometry versioning helper.

    'previous' holds last immutable records by zone_id; caller archives old
    records in durable state before replacing. Exact constituent-set changes
    create a NEW identity, rather than silently redraw an existing event's
    region. Candidate methods are not verified scoring methods. No candidate
    becomes active or receives formal star qualification through this helper.
    """
    previous={} if previous is None else previous
    cutoff=_utc(as_of); result={}
    if clustering.get("status")!="CANDIDATE_GEOMETRY_ONLY":
        raise ValueError("verified candidate-clustering input required")
    if any(_utc(x.observed_at)>cutoff for x in previous.values()):
        raise ValueError("version history cannot be replayed backward")
    for group in clustering["clusters"]:
        if any(_utc(z.created_at)>cutoff or _utc(z.confirmed_at)>cutoff for z in group):
            raise ValueError("future constituent")
        ids=tuple(sorted({z.zone_id for z in group})); tf=group[0].timeframe; kind=group[0].kind
        if any(z.timeframe!=tf or z.kind!=kind for z in group):
            raise ValueError("cluster identity mismatch")
        zoneid=_id(tf,kind,ids,"merged")
        # No same-date double counting; require five bars between confirmed
        # source-TF tests. Candidate methods without reaction do not add tests.
        unique={r.anchor_idx:r for z in group for r in z.reactions
                if r.state=="CONFIRMED" and r.available_idx is not None and _utc(r.confirmed_at)<=cutoff and _utc(r.last_observed_at)<=cutoff}
        tests=[]
        for idx in sorted(unique):
            if not tests or idx-tests[-1]>=5: tests.append(idx)
        newest=sorted(group,key=basis_recency_key,reverse=True)
        evidence=tuple(dict.fromkeys(z.zone_id for z in newest))[:5]
        methods=tuple(sorted({m for z in group for m in z.evidence_types}))
        lo=min(z.zone_lower for z in group); hi=max(z.zone_upper for z in group)
        old=previous.get(zoneid)
        signature=(lo,hi,evidence,methods,len(tests))
        old_signature=None if old is None else (old.zone_lower,old.zone_upper,old.evidence_ids,old.method_candidates,old.independent_test_lower_bound)
        when=cutoff.isoformat()
        if old and signature==old_signature:
            result[zoneid]=replace(old,observed_at=when)
        else:
            result[zoneid]=ClusterVersion(zoneid,tf,kind,lo,hi,ids,evidence,methods,len(tests),
                old.first_recognized_at if old else when,when,when,old.zone_version+1 if old else 1)
    return result
