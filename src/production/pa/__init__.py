"""Formal v4.2 PA (chapters 17–22, 28–32); independent of v4.2-V.

Input is a *causal* frozen signal evaluation plus explicit evidence. Unknown
common gates are NEVER inferred from OHLC or turned into formal qualification.
There is no brokerage integration or assumption that an order was submitted.
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from math import isfinite
from typing import Any, Mapping
import pandas as pd
import numpy as np
from src.patterns import valid_bar, pinbar, engulfing
from src.indicators import compute_indicators
from src.production.decisions.score import score_receipt,horizontal_obstacle_stars,typed_obstacle_bounds,typed_obstacle_id

TRUE="TRUE"; FALSE="FALSE"; UNKNOWN="UNKNOWN"
FORMAL_PATTERNS=("PINBAR","ENGULFING")

def tri(value):
    if isinstance(value,(bool,np.bool_)):return TRUE if bool(value) else FALSE
    if value is None or isinstance(value,str) and value==UNKNOWN:return UNKNOWN
    if isinstance(value,str) and value==TRUE:return TRUE
    return FALSE

def tri_and(*values):
    vals=[tri(v) for v in values]
    return FALSE if FALSE in vals else UNKNOWN if UNKNOWN in vals else TRUE

def finite(x):
    try: return isfinite(float(x))
    except (ValueError, TypeError): return False

def ts(x):
    try:
        t=pd.Timestamp(x)
        return None if pd.isna(t) else t
    except (ValueError,TypeError): return None

def before(x,y,strict=True):
    a,b=ts(x),ts(y)
    if a is None or b is None: return None
    if (a.tz is None)!=(b.tz is None): return None
    return bool(a<b if strict else a<=b)

def _jsonable(x):
    if isinstance(x,Mapping): return {str(k):_jsonable(v) for k,v in x.items()}
    if isinstance(x,(list,tuple)):return [_jsonable(v) for v in x]
    if isinstance(x,pd.Timestamp):return x.isoformat()
    if type(x).__module__.startswith("numpy") and hasattr(x,"item"):return _jsonable(x.item())
    if isinstance(x,float) and not isfinite(x):return None
    return x

def _attr(z,key,default=None):
    return z.get(key,default) if isinstance(z,Mapping) else getattr(z,key,default)

def _distance(lo,hi,zlo,zhi):
    return max(0.,zlo-hi,lo-zhi)

@dataclass(frozen=True)
class ZoneEvidence:
    zone_id: str
    zone_lower: float
    zone_upper: float
    kind: str
    confirmed_at: Any
    created_at: Any
    active: bool|None
    zone_stars: float|None
    associated_mn_w1: bool|None
    parent_stars: float|None=None
    timeframe: str="D1"
    zone_version: Any=1
    evidence_types: tuple=()
    source_verified: bool|None=None

    @classmethod
    def from_structure(cls,z,*,source_verified=None):
        return cls(str(_attr(z,"zone_id")),_attr(z,"zone_lower"),_attr(z,"zone_upper"),
                   _attr(z,"kind",_attr(z,"role")),_attr(z,"confirmed_at"),_attr(z,"created_at"),
                   _attr(z,"active"),_attr(z,"zone_stars",_attr(z,"star_level")),
                   _attr(z,"associated_mn_w1"),_attr(z,"parent_stars"),_attr(z,"timeframe","D1"),
                   _attr(z,"zone_version",1),tuple(_attr(z,"evidence_types",()) or ()),source_verified)

@dataclass(frozen=True)
class ObstacleEvidence:
    obstacle_id:str
    lower:float
    upper:float
    kind:str
    confirmed_at:Any
    created_at:Any
    valid:bool|None
    evidence_verified:bool|None
    stars:float|None=None
    evidence_type:str="support_resistance"

    @classmethod
    def from_structure(cls,z,*,evidence_verified=None):
        methods=tuple(_attr(z,"evidence_types",()) or ())
        # Chapter 29.1 independently permits these reviewed obstacle types,
        # even when a fused zone is not a >=3-star horizontal level.
        kind=next((m for m in ("role_conversion","density","trendline","channel","gap")
                   if m in methods),None)
        if kind is None:
            # §12.4 completion is only a prerequisite for position audit.
            # §29.1 does not authorize impulse/Fibonacci alone as a target.
            # A reviewed fused horizontal position may qualify via S/R, but
            # unknown or adjunct-only type must never be silently called S/R.
            kind=("support_resistance" if "horizontal" in methods
                  else "nonstandalone_adjunct" if set(methods)&{"impulse_origin","fibonacci"}
                  else "unknown")
        return cls(str(_attr(z,"zone_id")),_attr(z,"zone_lower"),_attr(z,"zone_upper"),
                   _attr(z,"kind"),_attr(z,"confirmed_at"),_attr(z,"created_at"),
                   _attr(z,"active"),evidence_verified,_attr(z,"zone_stars"),kind)

@dataclass(frozen=True)
class PATargetScope:
    """One exact-origin nearest/empty synthetic proof transport.

    Not a signer. The isolated raw bridge independently recomputes and
    binds each candidate's scope before using this transport. Real adapter
    explicitly rejects it; actual full obstacle set remains mandatory.
    """
    anchor:float
    prior_atr:float
    direction:str
    signal_at:Any
    disposition:str
    obstacle:ObstacleEvidence|None
    proof_id:str


@dataclass(frozen=True)
class QuoteEvidence:
    buy:float|None=None
    sell:float|None=None
    observed_at:Any=None
    source:str|None=None
    verified:bool|None=None

@dataclass(frozen=True)
class EntryEvidence:
    """Verified actual reference quote for the path, NOT a hypothetical fill."""
    price:float
    observed_at:Any
    source:str
    verified:bool=True
    first_available:bool|None=None
    # Explicit confirmation that lower TF or time-stamped tick/quote establishes
    # sequence in an otherwise ambiguous completed bar. No guessed OHLC order.
    path_sequence_resolved:bool|None=None

# Compatibility aliases; both methods consume the same source-bound technical path.
from src.production.lifecycle.live_quote_path import VerifiedLiveQuotePath as PALiveQuotePath, live_quote_path_digest as pa_live_quote_path_digest


@dataclass
class PAContext:
    instrument:str
    timeframe:str
    tick:float|None=None
    tick_verified:bool|None=None
    quote:QuoteEvidence|None=None
    quote_current:bool|None=None
    cost_win:float|None=None
    cost_loss:float|None=None
    costs_verified:bool|None=None
    cost_source:str|None=None
    path_references:dict[str,EntryEvidence]=field(default_factory=dict)
    data_quality:str|None=None
    data_checks:tuple[bool|None,...]=()
    market_directions:Mapping[str,str]=field(default_factory=dict)
    higher_retracement:float|None=None
    higher_structure_verified:bool|None=None
    zone_set_verified:bool|None=None
    obstacles_verified:bool|None=None
    scoped_target_lane:str|None=None
    scoped_targets:Mapping[str,PATargetScope]|None=None
    direction_allowed:bool|None=None
    liquidity_valuation_clear:bool|None=None
    path_conflict_clear:bool|None=None
    confirmation_boundary_clear:bool|None=None
    rr_gt8_reviewed:bool|None=None
    midpoint_structure_proven:bool|None=None
    # Independently supplied prior causal ATR (otherwise compute).
    atr20_before:float|None=None
    atr20_verified:bool|None=None
    # Optional explicit UTC or exchange-local cutoff for live quote beyond last closed bar.
    analysis_cutoff:Any=None
    cost_basis:Any=None
    live_quote_path:PALiveQuotePath|None=None
    # The typed adapter reconstructs an independently admitted whole quote
    # prefix. Completed-bar outcomes remain frozen; a conflicting earlier
    # quote boundary prevents a surviving path from claiming CURRENT.
    typed_full_quote_path:PALiveQuotePath|None=None
    # No live quotes are inferred from daily OHLC.

@dataclass
class PAPath:
    path_id:str
    entry_type:str
    intended_entry:float|None
    stop:float|None
    target:float|None
    status:str
    reason:str
    trigger_idx:int|None=None
    entry_reference:float|None=None
    effective_current_price:float|None=None
    rr_plan:float|None=None
    rr_current:float|None=None
    rr_net:float|None=None
    rr_status:str="UNKNOWN"
    current_valid:str=UNKNOWN
    score:float|None=None
    score_detail:dict=field(default_factory=dict)
    score_receipt:dict=field(default_factory=dict)
    formal_score_ready:str=UNKNOWN
    common_pass:str=UNKNOWN
    pa_pass:str=UNKNOWN
    eligible:str=UNKNOWN
    life:list=field(default_factory=list)

@dataclass
class PAResult:
    event_id:str
    instrument:str
    timeframe:str
    direction:str
    signal_idx:int
    signal_time:str
    pattern:str|None=None
    extended_patterns:list=field(default_factory=list)
    pattern_start_idx:int|None=None
    A_pass:str=UNKNOWN
    B_pass:str=UNKNOWN
    K:dict=field(default_factory=dict)
    PA_Stars:int=0
    PA_Signal:str=UNKNOWN
    PA_Pass:str=UNKNOWN
    Common_Pass:str=UNKNOWN
    eligible:str=UNKNOWN
    status:str="UNKNOWN"
    paths:list[PAPath]=field(default_factory=list)
    PA_Score:float|None=None
    PA_Observation_Score:float|None=None
    best_current_path:str|None=None
    RR_standard:float|None=None
    RR_best:float|None=None
    PA_plus:str=UNKNOWN
    PA_plus_checks:dict=field(default_factory=dict)
    structure_arrival:dict=field(default_factory=dict)
    evidence:dict=field(default_factory=dict)
    reasons:list=field(default_factory=list)
    implementation_status:str="PARTIAL"
    def to_dict(self):
        return _jsonable(asdict(self))

def _combined(frame,start,end):
    subset=frame.iloc[start:end+1]
    return {"open":float(subset.iloc[0].open),"close":float(subset.iloc[-1].close),
            "high":float(subset.high.max()),"low":float(subset.low.min()),"is_closed":True}

def _is_colour(row,long):
    return row["close"]>row["open"] if long else row["close"]<row["open"]

def _pattern_metrics(row):
    h,l,o,c=(float(row[k]) for k in ("high","low","open","close"))
    return h-l,abs(c-o),h-max(o,c),min(o,c)-l

def _extended(f,i,d,zone,atr):
    """Only defined lengths; labels experimental/auxiliary, never promote to core."""
    row=f.iloc[i]; labels=[]; long=d=="long"; F,B,U,L=_pattern_metrics(row)
    for n in (2,3):
        if i>=n-1 and pinbar(_combined(f,i-n+1,i),d):
            labels.append(f"SYNTHETIC_PINBAR_{n}")
    if F>0:
        if L>=2*B and L>U: labels.append("HAMMER" if long else "HANGING_MAN")
        # 'Long upper wick' has no quantitative threshold in the original.
        # Diagnostic symmetric 2x-body implementation; not a core signal.
        if U>=2*B and U>L: labels.append("INVERTED_HAMMER_WAIT_VERIFY" if long else "SHOOTING_STAR")
        if row.open==row.close: labels.append("DOJI")
        elif B<=.1*F: labels.append("NEAR_DOJI")
    if i>=1:
        a=f.iloc[i-1]
        lowprev,highprev=sorted((a.open,a.close))
        lowcur,highcur=sorted((row.open,row.close))
        if lowprev<=lowcur<=highcur<=highprev: labels.append("HARAMI")
        if a.low<=row.low and row.high<=a.high and (a.low<row.low or row.high<a.high): labels.append("INSIDE_BAR")
        mid=(a.open+a.close)/2
        if long and a.close<a.open and row.close>row.open and mid<row.close<a.open: labels.append("PIERCING")
        if not long and a.close>a.open and row.close<row.open and a.open<row.close<mid: labels.append("DARK_CLOUD")
    if i>=2:
        a,m,b=(f.iloc[k] for k in (i-2,i-1,i))
        ba=abs(a.close-a.open); bm=abs(m.close-m.open); bb=abs(b.close-b.open)
        if ba>0 and bm<=.5*ba and bb>=.5*ba:
            if long and a.close<a.open and b.close>b.open and b.close>(a.open+a.close)/2: labels.append("MORNING_STAR")
            if not long and a.close>a.open and b.close<b.open and b.close<(a.open+a.close)/2: labels.append("EVENING_STAR")
    if zone and finite(atr):
        for j in range(max(0,i-2),i):
            earlier=f.iloc[j]
            if before(zone.confirmed_at,f.index[j]) is not True or before(zone.created_at,f.index[j]) is not True: continue
            if long and earlier.low<zone.zone_lower and row.close>zone.zone_upper:
                labels.append("FALSE_BREAK_SEQUENCE"); break
            if not long and earlier.high>zone.zone_upper and row.close<zone.zone_lower:
                labels.append("FALSE_BREAK_SEQUENCE"); break
    return labels

def _stars(z):
    if z.timeframe in {"MN","W1"}: return z.zone_stars
    return z.parent_stars

def _role_age_zone(z,d,at):
    if z is None: return UNKNOWN
    valid_bounds=finite(z.zone_lower) and finite(z.zone_upper) and 0<z.zone_lower<=z.zone_upper
    return tri_and(valid_bounds,z.active,z.source_verified,
                   before(z.confirmed_at,at),before(z.created_at,at),
                   z.associated_mn_w1, None if not finite(_stars(z)) else float(_stars(z))>=3.5,
                   z.kind==("support" if d=="long" else "resistance"))

def _target(obstacles,d,entry,atr,at,exclude,*,complete=True):
    """Nearest causal barrier; audited empty is FALSE, unresolved is UNKNOWN.

    Evidence not verified is not equivalent to a verified exclusion. In
    particular an unknown role, unknown stars or missing nearer evidence
    may not be skipped merely because a farther known target is attractive.
    """
    obstacles=tuple(obstacles)
    if (complete is not True or not finite(entry) or not finite(atr) or
            entry<=0 or atr<=0 or any(not typed_obstacle_id(z.obstacle_id) for z in obstacles)
            or len({z.obstacle_id for z in obstacles})!=len(obstacles)):
        return None,UNKNOWN
    candidates=[]; unknown_dist=[]
    expected="resistance" if d=="long" else "support"
    opposite="support" if d=="long" else "resistance"
    for z in obstacles:
        if z.obstacle_id==exclude: continue
        causal=tri_and(before(z.confirmed_at,at,False),before(z.created_at,at,False))
        if causal==FALSE: continue  # explicitly future, never available at freeze
        reviewed=z.evidence_verified is True and causal==TRUE
        if z.valid is False and reviewed: continue
        if z.kind==opposite and reviewed: continue
        if not typed_obstacle_bounds(z.lower,z.upper):
            unknown_dist.append(0); continue
        near=z.lower if d=="long" else z.upper
        distance=near-entry if d=="long" else entry-near
        if distance<0:
            if z.lower<=entry<=z.upper: distance=0
            else: continue
        if distance>4*atr: continue
        kind=str(z.evidence_type).lower()
        if reviewed and z.valid is True and z.kind in (expected,"both"):
            stars=horizontal_obstacle_stars(z.stars) if kind=="support_resistance" else None
            if kind=="support_resistance" and stars is not None and stars<3:
                continue
            evidence_ok=(stars is not None and stars>=3) if kind=="support_resistance" else kind in {"density","trendline","channel","gap","role_conversion"}
            if causal==TRUE and evidence_ok:
                candidates.append((distance,z.obstacle_id,z));continue
        unknown_dist.append(distance)
    nearest=min(candidates,key=lambda x:(x[0],x[1]),default=None)
    if unknown_dist and (nearest is None or min(unknown_dist)<=nearest[0]): return None,UNKNOWN
    return (nearest[2],TRUE) if nearest else (None,FALSE)

def _path_target(ctx,obstacles,key,d,anchor,atr,at,exclude):
    """Return independent per-origin target, availability and verified bit.

    Legacy full-universe behavior is untouched. In scoped synthetic mode
    missing, wrong-origin, stale, wrong-side or unreadable scope stays
    UNKNOWN for this path only, not false or another path's nearest.
    """
    if ctx.scoped_targets is None and ctx.scoped_target_lane is None:
        x,state=_target(obstacles,d,anchor,atr,at,exclude,complete=ctx.obstacles_verified)
        return x,state,ctx.obstacles_verified,None
    if ctx.scoped_target_lane!="SYNTHETIC_SCOPED_PA_RULE_AUDIT_ONLY":return None,UNKNOWN,None,None
    try:
        s=ctx.scoped_targets.get(key)
        if (not isinstance(s,PATargetScope) or not finite(anchor) or not finite(atr)
            or float(s.anchor)!=float(anchor) or float(s.prior_atr)!=float(atr)
            or s.direction!=d or ts(s.signal_at)!=ts(at)
            or not isinstance(s.proof_id,str) or len(s.proof_id)!=64
            or any(c not in "0123456789abcdef" for c in s.proof_id)):
            return None,UNKNOWN,None,None
        if s.disposition=="AUDITED_EMPTY_4ATR" and s.obstacle is None:
            return None,FALSE,True,s.proof_id
        if s.disposition!="AUDITED_NEAREST" or type(s.obstacle) is not ObstacleEvidence:
            return None,UNKNOWN,None,None
        x,state=_target((s.obstacle,),d,anchor,atr,at,exclude,complete=True)
        return (x,TRUE,True,s.proof_id) if state==TRUE and x==s.obstacle else (None,UNKNOWN,None,None)
    except (AttributeError,TypeError,ValueError):return None,UNKNOWN,None,None


def pa_scope_anchors(frame,direction,signal_idx,pattern_name,tick):
    """Original E1 signal close, breakout and three limit anchors.

    Independent exact signal-time scope is required for each distinct
    origin; no later quote substitutes for the E1 frozen target. The
    pattern's start determines prior ATR, including a two-bar engulfing.
    """
    if direction not in ("long","short") or not finite(tick) or tick<=0 or not 0<=signal_idx<len(frame):
        raise ValueError("INVALID_PA_SCOPE_ANCHOR_INPUT")
    i=signal_idx
    if pattern_name=="PINBAR" and pinbar(frame.iloc[i],direction):start=i
    elif pattern_name=="ENGULFING" and i>0 and engulfing(frame.iloc[i-1],frame.iloc[i],direction):start=i-1
    else:raise ValueError("PA_SCOPE_CORE_PATTERN_NOT_OBSERVED")
    sig=_combined(frame,start,i);F,_,_,_=_pattern_metrics(sig)
    H,Lo,C=sig["high"],sig["low"],sig["close"];long=direction=="long"
    be=float(H+tick if long else Lo-tick)
    out={"STANDARD":float(C),"E1":float(C),"E2":be,"E3_BODY":be,"E3_RANGE":be,"E4":be}
    for name,ratio in (("E5",.382),("E6",.5),("E7",.618)):
        out[name]=float(H-ratio*F if long else Lo+ratio*F)
    return start,out


def _rr(entry,stop,target,d,win=0.,loss=0.):
    if not all(finite(v) for v in (entry,stop,target,win,loss)):return None
    if min(entry,stop,target)<=0 or min(win,loss)<0:return None
    risk,reward=(entry-stop,target-entry) if d=="long" else (stop-entry,entry-target)
    return float((reward-win)/(risk+loss)) if risk>0 and reward>0 else None

def _quote_valid(ctx,signal_time,cutoff):
    q=ctx.quote
    if q is None:return UNKNOWN
    p=q.buy if ctx._direction=="long" else q.sell
    return tri_and(q.verified,ctx.quote_current,bool(q.source),None if not finite(p) else p>0,
                   before(signal_time,q.observed_at),before(q.observed_at,cutoff,False))

def _cost_gate(ctx):
    return tri_and(ctx.costs_verified,bool(ctx.cost_source),
                   None if not finite(ctx.cost_win) or not finite(ctx.cost_loss) else min(ctx.cost_win,ctx.cost_loss)>=0)

def _score(d,z,ctx,stars,touched,reaction,rr,status,age,checks):
    receipt=score_receipt("PA",direction=d,periods=ctx.market_directions,
        zone_stars=_stars(z) if z else None,zone_touched=touched,reaction_atr=reaction,
        pa_stars=stars,signal_checks=checks,rr_net=rr,
        rr_verified=True if rr is not None else None,rr_high_reviewed=ctx.rr_gt8_reviewed,
        entry_state=status,confirmed_age_bars=age)
    points=receipt["points"]
    detail={"environment":points["environment"],"environment_detail":receipt["environment_detail"],
            "zone_quality":points["zone_quality"],"pa_quality":points["signal_quality"],
            "net_rr_score":points["net_rr"],"execution_score":points["execution"]}
    return receipt["score"],detail,receipt


def _common(ctx,zone_gate,path,rr,signal):
    dq=None if ctx.data_quality is None else ctx.data_quality in {"S","A","B"}
    checks=tri_and(*ctx.data_checks) if len(ctx.data_checks)==5 else UNKNOWN
    # Missing decisive path evidence is UNKNOWN, not a proved inactive path.
    # Known waiting, terminal and explicit path-order conflict remain false.
    activity=None if path.status=="UNKNOWN" else path.status=="CURRENT"
    return tri_and(dq,checks,zone_gate,signal.direction in {"long","short"},path.current_valid,
                   None if path.stop is None or path.target is None else activity,
                   ctx.obstacles_verified,None if rr is None else rr>=1.5,
                   activity,ctx.path_conflict_clear,ctx.direction_allowed,ctx.liquidity_valuation_clear)

def _structure_arrival(f,start,d,atr,signal):
    if start<5 or not finite(atr) or atr<=0:return {"status":"NOT_RUN","reason":"MISSING_PRIOR5_OR_ATR"}
    p=f.iloc[start-5:start]; closes=p.close.astype(float).tolist()
    net=closes[-1]-closes[0]; total=sum(abs(b-a) for a,b in zip(closes,closes[1:]))
    endpoint=float(signal["low"])<=float(p.low.min()) if d=="long" else float(signal["high"])>=float(p.high.max())
    eff=abs(net)/total if total else 0
    passed=abs(net)>=atr and eff>=.60 and (net<0 if d=="long" else net>0) and endpoint
    return {"status":"EXPERIMENT_ONLY","passed":passed,"netmove":abs(net),"efficiency":eff,"endpoint":endpoint}

def _hit(bar,price,mode,d):
    if mode=="breakout": return bar.high>=price if d=="long" else bar.low<=price
    if mode=="limit": return bar.low<=price if d=="long" else bar.high>=price
    raise ValueError(mode)

def _live_quote_path_terminal(path,ref,d,ctx,cutoff,last_completed,signal_time):
    from src.production.lifecycle.live_quote_path import review_live_quote_path
    tape=ctx.live_quote_path
    if tape is None:return None
    if ctx.quote is None:return "PATH_UNKNOWN","LIVE_QUOTE_PATH_EVIDENCE_INVALID",None
    return review_live_quote_path(tape,direction=d,stop=path.stop,target=path.target,source=ctx.quote.source,
        ref_source=ref.source,ref_at=ref.observed_at,ref_price=ref.price,current_at=ctx.quote.observed_at,
        current_bid=ctx.quote.sell,current_ask=ctx.quote.buy,last_completed=last_completed,
        known_not_before=signal_time,cutoff=cutoff)


def _lifecycle(path,f,i,end,d,ctx,cutoff):
    """Evaluate bar-by-bar after signal close. No intrabar assumption."""
    if path.intended_entry is None or path.stop is None or path.target is None:
        path.status="UNKNOWN"; path.reason="MISSING_PLAN_EVIDENCE";return
    path.rr_plan=_rr(path.intended_entry,path.stop,path.target,d)
    ref=ctx.path_references.get(path.path_id)
    valid_ref=(ref is not None and ref.verified is True and bool(ref.source) and finite(ref.price) and ref.price>0
               and before(f.index[i],ref.observed_at) is True and before(ref.observed_at,cutoff,False) is True
               and (path.entry_type!="next_quote" or ref.first_available is True))
    # E1's later first actual quote may already cross its signal-frozen
    # target/protection. Preserve a chronological terminal classification
    # rather than replacing the target or dropping the event at RR arithmetic.
    ordered_boundaries=path.stop<path.target if d=="long" else path.target<path.stop
    if path.rr_plan is None and not (path.entry_type=="next_quote" and valid_ref and ordered_boundaries):
        path.status="INVALID";path.reason="PRICE_ORDER_INVALID";return
    if valid_ref and path.entry_type in {"breakout","limit"}:
        expected = (ref.price>=path.intended_entry if d=="long" else ref.price<=path.intended_entry) if path.entry_type=="breakout" else (ref.price<=path.intended_entry if d=="long" else ref.price>=path.intended_entry)
        if not expected:valid_ref=False
    triggered=False; live_trigger=False
    for j in range(i+1,end+1):
        # Once the event horizon ended, later bars cannot revise its known
        # expiry or turn it into a retrospective completion/invalidation.
        if triggered and j-i>6:
            path.status="EXPIRED";path.reason="CONFIRMED_OPPORTUNITY_EXPIRED";return
        if not triggered and (j-i>3 or path.entry_type=="next_quote" and j-i>1):
            path.status="EXPIRED";path.reason="ENTRY_WINDOW_EXPIRED";return
        bar=f.iloc[j]
        if not valid_bar(bar):
            path.status="UNKNOWN";path.reason="DECISIVE_BAR_INVALID";return
        if triggered and j-i==6:
            # §30.4/31.6 frozen 20261224.1: the sixth legal completed bar
            # still receives historical freshness 1, never a live score.
            path.life.append({"idx":j,"status":"FINAL_TRACKING_BAR_PROCESSED","history_freshness":1})
        target_hit=bar.high>=path.target if d=="long" else bar.low<=path.target
        stop_hit=bar.low<=path.stop if d=="long" else bar.high>=path.stop
        if not triggered:
            if path.entry_type=="next_quote":
                # Actual ref must have occurred before this completed bar ended.
                entry_hit=valid_ref and before(ref.observed_at,f.index[j],False) is True and (j==i+1)
            else: entry_hit=_hit(bar,path.intended_entry,path.entry_type,d)
            if entry_hit:
                path.trigger_idx=j;triggered=True
                path.life.append({"idx":j,"status":"TRIGGERED_REFERENCE_ONLY"})
                if target_hit or stop_hit:
                    # Boolean resolution alone cannot identify the proven first
                    # event. Distinct verified lower-TF outcome integration is
                    # still NOT_RUN; conservatively freeze.
                    path.status="PATH_UNKNOWN";path.reason="ENTRY_AND_BOUNDARY_SAME_BAR";return
            elif target_hit or stop_hit:
                path.status="MISSED" if target_hit else "INVALID"
                path.reason="TARGET_BEFORE_ENTRY" if target_hit else "STOP_BEFORE_ENTRY";return
        else:
            if stop_hit and target_hit:
                path.status="PATH_UNKNOWN";path.reason="BOTH_BOUNDARIES_SAME_BAR";return
            if stop_hit or target_hit:
                path.status="INVALID" if stop_hit else "COMPLETED"
                path.reason="STOP_TOUCHED" if stop_hit else "TECHNICAL_TARGET_TOUCHED";return
    # Final sixth bar prices/ordering were handled above. Expire before
    # reading any post-close quote, preserving the historical diagnostic.
    if triggered and end-i>=6:
        path.status="EXPIRED";path.reason="CONFIRMED_OPPORTUNITY_EXPIRED";path.current_valid=FALSE;return
    # The third completed bar was already checked for a waiting breakout/
    # retracement. A quote after that bar cannot revise the expired plan.
    if not triggered and path.entry_type in {"breakout","limit"} and end-i>=3:
        path.status="EXPIRED";path.reason="ENTRY_WINDOW_EXPIRED";return
    # Can also trigger on a verified current quote after most recent completed
    # candle. This is only technical execution reference, never a claim of fill.
    q=ctx.quote
    live=None if q is None else q.buy if d=="long" else q.sell
    quote_ok=_quote_valid(ctx,f.index[i],cutoff)==TRUE
    if not triggered and quote_ok and finite(live):
        # E1 first reference precedes the later current quote. The preceding
        # completed bars have already been checked, including ambiguity.
        if path.entry_type=="next_quote" and valid_ref and before(ref.observed_at,q.observed_at,False) is True:
            if ref.price<=path.stop if d=="long" else ref.price>=path.stop:
                path.status="INVALID";path.reason="ENTRY_REFERENCE_THROUGH_PROTECTION";path.current_valid=FALSE;return
            if ref.price>=path.target if d=="long" else ref.price<=path.target:
                path.status="MISSED";path.reason="ENTRY_REFERENCE_ALREADY_AT_TARGET";path.current_valid=FALSE;return
        live_target=live>=path.target if d=="long" else live<=path.target
        live_stop=live<=path.stop if d=="long" else live>=path.stop
        if live_target or live_stop:
            path.status="MISSED" if live_target else "INVALID"
            path.reason="CURRENT_TARGET_BEFORE_ENTRY" if live_target else "CURRENT_STOP_BEFORE_ENTRY"
            return
        if path.entry_type=="next_quote":
            triggered=valid_ref and (end-i==0 or end-i==1 and before(ref.observed_at,f.index[i+1],False) is True)
        elif end-i<3:
            triggered=(live>=path.intended_entry if d=="long" else live<=path.intended_entry) if path.entry_type=="breakout" else (
                live<=path.intended_entry if d=="long" else live>=path.intended_entry)
        if triggered:
            path.trigger_idx=end
            live_trigger=True
    age=end-i
    if not triggered:
        if path.entry_type=="next_quote" and age>=1:
            path.status="UNKNOWN";path.reason="FIRST_ACTUAL_QUOTE_UNVERIFIED"
        elif age>=3:
            path.status="EXPIRED";path.reason="ENTRY_WINDOW_EXPIRED"
        else:
            path.status="WAIT_ENTRY";path.reason="ENTRY_NOT_TRIGGERED"
        return
    if age>6:
        path.status="EXPIRED";path.reason="CONFIRMED_OPPORTUNITY_EXPIRED";return
    if not valid_ref or not quote_ok:
        path.status="UNKNOWN";path.reason="ACTUAL_REFERENCE_OR_CURRENT_QUOTE_UNVERIFIED";return
    # An entry reference from before the trigger close can be legitimate, but
    # never use reference from before the preceding bar close as proof of a later path.
    if path.trigger_idx is not None and path.trigger_idx>i+1:
        if before(f.index[path.trigger_idx-1],ref.observed_at) is not True:
            path.status="UNKNOWN";path.reason="REFERENCE_PRECEDES_PATH_TRIGGER";return
    if not live_trigger and path.trigger_idx is not None and before(ref.observed_at,f.index[path.trigger_idx],False) is not True:
        path.status="UNKNOWN";path.reason="REFERENCE_NOT_OBSERVED_BY_TRIGGER_BAR_CLOSE";return
    if before(ref.observed_at,q.observed_at,False) is not True:
        path.status="UNKNOWN";path.reason="CURRENT_QUOTE_PRECEDES_ENTRY_REFERENCE";return
    if not finite(live):
        path.status="UNKNOWN";path.reason="CURRENT_PRICE_MISSING";return
    if ctx.typed_full_quote_path is not None:
        from src.production.lifecycle.live_quote_path import review_live_quote_path
        full=ctx.typed_full_quote_path
        conflicting=review_live_quote_path(full,direction=d,stop=path.stop,target=path.target,
            source=q.source,ref_source=ref.source,ref_at=ref.observed_at,ref_price=ref.price,
            current_at=q.observed_at,current_bid=q.sell,current_ask=q.buy,
            last_completed=f.index[i],known_not_before=f.index[i],cutoff=cutoff)
        # Never replace an already completed/expired bar outcome (returned
        # above). An inconsistent earlier executable quote makes the still
        # surviving opportunity UNKNOWN rather than pretending a fill or
        # silently allowing the more favorable bar-only lifecycle.
        if conflicting is not None and (conflicting[2] is None or conflicting[2]<=f.index[end]):
            path.status="PATH_UNKNOWN";path.reason="TYPED_COMPLETED_QUOTE_HISTORY_CONFLICT"
            path.current_valid=UNKNOWN
            path.life.append({"status":path.status,"reason":path.reason,
                              "observed_at":str(conflicting[2]) if conflicting[2] is not None else None,
                              "boundary_status":conflicting[0],"boundary_reason":conflicting[1],
                              "quote_path_sha256":getattr(full,"evidence_sha256",None),
                              "interpretation":"TYPED_FULL_QUOTE_HISTORY_NOT_FILL"})
            return
        if conflicting is None:
            path.life.append({"status":"TYPED_FULL_QUOTE_HISTORY_VERIFIED_NO_BOUNDARY",
                              "quote_path_sha256":full.evidence_sha256,
                              "interpretation":"TYPED_FULL_QUOTE_HISTORY_NOT_FILL"})
    terminal=_live_quote_path_terminal(path,ref,d,ctx,cutoff,f.index[end],f.index[i])
    if terminal is not None:
        path.status,path.reason,at=terminal
        path.current_valid=UNKNOWN if path.status=="PATH_UNKNOWN" else FALSE
        path.life.append({"status":path.status,"reason":path.reason,"observed_at":str(at) if at is not None else None,
                          "quote_path_sha256":ctx.live_quote_path.evidence_sha256 if isinstance(ctx.live_quote_path,PALiveQuotePath) else None,
                          "interpretation":"TECHNICAL_BOUNDARY_OBSERVATION_NOT_FILL"})
        return
    if isinstance(ctx.live_quote_path,PALiveQuotePath):
        path.life.append({"status":"LIVE_QUOTE_PATH_VERIFIED_NO_BOUNDARY",
                          "quote_path_sha256":ctx.live_quote_path.evidence_sha256,
                          "interpretation":"TECHNICAL_BOUNDARY_OBSERVATION_NOT_FILL"})
    # A verified path trigger/reference already outside the frozen protection
    # or target cannot be rescued by a later quote. The max/min RR reference
    # is an arithmetic convention, not evidence that entry was executable.
    # Prior completed bars and reference timing were checked above first.
    if ref.price<=path.stop if d=="long" else ref.price>=path.stop:
        path.status="INVALID";path.reason="ENTRY_REFERENCE_THROUGH_PROTECTION";path.current_valid=FALSE;return
    if ref.price>=path.target if d=="long" else ref.price<=path.target:
        path.status="MISSED";path.reason="ENTRY_REFERENCE_ALREADY_AT_TARGET";path.current_valid=FALSE;return
    # The conservative max/min RR reference is not a price-path observation:
    # in particular max(ref, live) for a long can hide a fresh stop touch.
    if live<=path.stop if d=="long" else live>=path.stop:
        path.status="INVALID";path.reason="CURRENT_STOP_TOUCHED";path.current_valid=FALSE;return
    if live>=path.target if d=="long" else live<=path.target:
        path.status="COMPLETED";path.reason="CURRENT_TARGET_TOUCHED";path.current_valid=FALSE;return
    if path.entry_type=="breakout" and (live<path.intended_entry if d=="long" else live>path.intended_entry):
        path.status="WAIT_ENTRY";path.reason="BREAKOUT_BOUNDARY_NO_LONGER_HELD";return
    if path.entry_type=="limit" and (live>path.intended_entry if d=="long" else live<path.intended_entry):
        path.status="WAIT_ENTRY";path.reason="CURRENT_LIMIT_PRICE_NOT_AVAILABLE";return
    if ctx.confirmation_boundary_clear is not True:
        path.status="UNKNOWN" if ctx.confirmation_boundary_clear is None else "WAIT_ENTRY"
        path.reason="CONFIRMATION_BOUNDARY_NOT_VERIFIED";return
    path.entry_reference=float(ref.price)
    effective=max(ref.price,live) if d=="long" else min(ref.price,live)
    path.effective_current_price=float(effective)
    path.rr_current=_rr(effective,path.stop,path.target,d)
    if path.rr_current is None:
        path.status="COMPLETED" if (effective>=path.target if d=="long" else effective<=path.target) else "INVALID"
        path.reason="CURRENT_PRICE_OUTSIDE_VALID_BOUNDARY";return
    if _cost_gate(ctx)!=TRUE:
        if finite(ctx.cost_win) and finite(ctx.cost_loss):
            path.rr_net=_rr(effective,path.stop,path.target,d,ctx.cost_win,ctx.cost_loss)
            path.rr_status="ESTIMATED"
        path.status="UNKNOWN";path.reason="ACTUAL_COST_UNVERIFIED";return
    path.rr_net=_rr(effective,path.stop,path.target,d,ctx.cost_win,ctx.cost_loss)
    path.rr_status="VERIFIED"
    if path.rr_net is None or path.rr_net<1.5:
        path.status="INVALID";path.reason="NET_RR_BELOW_THRESHOLD";path.current_valid=FALSE;return
    if path.rr_net>8 and ctx.rr_gt8_reviewed is not True:
        path.status="UNKNOWN";path.reason="HIGH_RR_REVIEW_REQUIRED";return
    path.status="CURRENT";path.reason="VERIFIED_EXECUTION_REFERENCE";path.current_valid=TRUE

def pa_plus_confirmation_e(frame, direction, signal_idx, cutoff_idx, signal_high, signal_low):
    """§22 e: two consecutive completed closes beyond frozen signal extremum.

    Use at most the first three complete execution bars. An unknown/invalid
    bar is not a demonstrated failed enhancement. Return first observable
    confirmation index, never backfill to the signal or to entry.
    """
    if direction not in {"long","short"} or "is_closed" not in frame or not 0<=signal_idx<=cutoff_idx<len(frame) or not finite(signal_high) or not finite(signal_low):
        return UNKNOWN,None
    observed=[]
    for j in range(signal_idx+1,min(cutoff_idx,signal_idx+3)+1):
        b=frame.iloc[j]
        if not valid_bar(b):observed.append(None)
        else:observed.append(bool(b.close>signal_high if direction=="long" else b.close<signal_low))
        if len(observed)>=2 and observed[-2] is True and observed[-1] is True:
            return TRUE,j
    if cutoff_idx<signal_idx+3 or None in observed:return UNKNOWN,None
    return FALSE,None

def evaluate_pa(frame, direction, signal_idx, zone:ZoneEvidence|None, obstacles,
                context:PAContext, cutoff_idx=None, pattern_name=None):
    """Evaluate one independently selected core-pattern candidate at a close.

    Pass a frozen zone from strictly before *start* of the pattern. Obstacles
    must be the causal list known at signal close; candidate target freezes.
    Explicit context evidence is mandatory for actual cost/quote and chapter
    32 gates. 'UNKNOWN' is intentionally not equivalent to a failed/no signal.
    """
    d=direction
    if d not in {"long","short"}:raise ValueError("invalid direction")
    if not 0<=signal_idx<len(frame):raise IndexError("signal index out of range")
    if cutoff_idx is None:cutoff_idx=len(frame)-1
    if not signal_idx<=cutoff_idx<len(frame):raise IndexError("invalid cutoff")
    ctx=context
    # No mutation of caller-owned context.
    from copy import copy
    ctx=copy(context);ctx._direction=d
    i=signal_idx
    signal_time=str(frame.index[i]); zone_id=zone.zone_id if zone else "UNKNOWN"
    r=PAResult(f"{ctx.instrument}|{ctx.timeframe}|{zone_id}|PA|{d}|{signal_time}",
               ctx.instrument,ctx.timeframe,d,i,signal_time)
    if not frame.index.is_monotonic_increasing or not frame.index.is_unique:
        r.reasons.append("INVALID_INDEX");return r
    f=frame.iloc[:cutoff_idx+1]
    if "is_closed" not in f or not all(valid_bar(row) for _,row in f.iloc[:i+1].iterrows()):
        r.reasons.append("OHLC_OR_CLOSED_EVIDENCE_MISSING");return r
    signal_cutoff=frame.index[i]
    cutoff=ctx.analysis_cutoff if ctx.analysis_cutoff is not None else f.index[-1]
    if before(f.index[-1],cutoff,False) is not True:
        r.reasons.append("ANALYSIS_CUTOFF_BEFORE_LAST_BAR");return r
    row=f.iloc[i]; core=[]
    if pinbar(row,d): core.append(("PINBAR",i))
    if i>0 and engulfing(f.iloc[i-1],row,d):core.append(("ENGULFING",i-1))
    # Separate candidate identity for each core pattern; default ordering is deterministic.
    selected=next((x for x in core if pattern_name is None or x[0]==pattern_name),None)
    start=selected[1] if selected else i
    r.pattern=selected[0] if selected else None
    r.pattern_start_idx=start
    r.evidence["core_patterns"]=[p[0] for p in core]
    r.evidence["extended_pattern_limitations"]={"DOUBLE_TOP_BOTTOM":"NOT_RUN_REQUIRES_CONFIRMED_STRUCTURAL_PIVOT_PAIR", "INVERTED_HAMMER":"WAIT_LATER_BULLISH_CONFIRMATION_AUXILIARY_ONLY", "LONG_UPPER_WICK":"DIAGNOSTIC_THRESHOLD_2X_BODY_NOT_FORMAL"}
    atr=ctx.atr20_before if ctx.atr20_verified is True else None
    if atr is None:
        ind=compute_indicators(f.iloc[:i+1]); atr=ind.iloc[start].atr20_prev
    r.evidence["atr20_before_pattern"]=float(atr) if finite(atr) else None
    r.extended_patterns=_extended(f,i,d,zone,atr)
    if not selected:
        r.PA_Signal=FALSE;r.PA_Pass=FALSE;r.eligible=FALSE;r.status="NO_SIGNAL"
        r.reasons.append("NO_STANDARD_PINBAR_OR_ENGULFING");return r
    sig=_combined(f,start,i)
    F,B,U,L=_pattern_metrics(sig); long=d=="long"; H=sig["high"]; Lo=sig["low"]; C=sig["close"]
    r.evidence.update({"signal_ohlc":sig,"F":F,"B":B,"upper":U,"lower":L,
                       "zone":asdict(zone) if zone else None,"pattern_start_at":str(f.index[start])})
    if not finite(atr) or atr<=0:
        r.reasons.append("ATR20_WARMUP_OR_EVIDENCE_MISSING");return r
    if zone is None:
        r.A_pass=FALSE if ctx.zone_set_verified is True else UNKNOWN
        r.reasons.append("NO_PRIOR_ZONE")
        touched=False;reaction=0.
    else:
        zlo,zhi=zone.zone_lower,zone.zone_upper
        zone_gate=_role_age_zone(zone,d,f.index[start])
        if finite(zlo) and finite(zhi) and zlo<=zhi:
            distance=_distance(Lo,H,zlo,zhi)
            close_distance=_distance(C,C,zlo,zhi)
            touched=distance==0
            reaction=max(0.,C-zhi if long else zlo-C)/atr
            r.A_pass=tri_and(zone_gate,distance<=.25*atr,close_distance<=5*atr)
            r.evidence.update({"touch":touched,"signal_zone_distance_atr":distance/atr,"close_zone_distance_atr":close_distance/atr})
        else:
            r.A_pass=tri_and(zone_gate,False);touched=False;reaction=0.
    if start>=3:
        p=f.iloc[start-3:start]; closes=p.close.to_list()
        trend=all(a>b for a,b in zip(closes,closes[1:])) if long else all(a<b for a,b in zip(closes,closes[1:]))
        endpoint=Lo<=p.low.min() if long else H>=p.high.max()
        r.B_pass=tri_and(bool(trend),bool(endpoint))
    r.structure_arrival=_structure_arrival(f,start,d,atr,sig)
    # No K stars if either fundamental premise is known false; missing proof
    # is retained in K statuses rather than fabricated 0-star pass.
    if r.A_pass!=TRUE or r.B_pass!=TRUE:
        r.K={k:UNKNOWN for k in ("K1","K2","K3","K4","K5")}
        r.PA_Signal=tri_and(r.A_pass,r.B_pass);r.PA_Pass=r.PA_Signal;r.eligible=r.PA_Signal
        r.status="REJECTED" if r.PA_Signal==FALSE else "UNKNOWN"
        return r
    # Standard RR nearest verified obstacle frozen at signal close; reference H/L.
    barrier,barrier_status,standard_verified,standard_proof=_path_target(ctx,obstacles,"STANDARD",d,C,atr,signal_cutoff,zone_id)
    r.evidence["obstacle"]=asdict(barrier) if barrier else None
    r.evidence["obstacle_list_verified"]=ctx.obstacles_verified
    if ctx.scoped_targets is not None:
        r.evidence["standard_scoped_target_verified"]=standard_verified
        r.evidence["standard_scoped_target_proof_id"]=standard_proof
    if barrier and standard_verified is True:
        near=barrier.lower if long else barrier.upper
        r.RR_standard=(near-H)/F if long else (Lo-near)/F
    pre=f.iloc[max(0,start-20):start]
    k1=None if len(pre)<20 else F>=atr and F>=1.5*float((pre.high-pre.low).median())
    k2=Lo<=zone.zone_lower-.3*atr and C>zone.zone_upper if long else H>=zone.zone_upper+.3*atr and C<zone.zone_lower
    if start>0:
        left=f.iloc[start-1]
        k3=left.low<=min(sig["open"],C) and max(sig["open"],C)<=left.high and F>(left.high-left.low)
    else:k3=None
    ref_tf={"D1":"W1","H4":"D1"}.get(ctx.timeframe)
    higher=str(ctx.market_directions.get(ref_tf,"UNKNOWN")).lower()
    trend_ok=higher in ({"long","up","bullish","上涨"} if long else {"short","down","bearish","下跌"})
    k4=None if ctx.higher_structure_verified is not True or higher=="unknown" or not finite(ctx.higher_retracement) or ref_tf is None else trend_ok and 0<=ctx.higher_retracement<=.618
    k5= r.RR_standard>=1.5 if r.RR_standard is not None else None if barrier_status==UNKNOWN or standard_verified is not True else False
    r.K={f"K{j}":tri(bool(k) if k is not None else None) for j,k in enumerate((k1,k2,k3,k4,k5),1)}
    r.PA_Stars=sum(x==TRUE for x in r.K.values())
    maxstars=r.PA_Stars+sum(x==UNKNOWN for x in r.K.values())
    r.PA_Signal=TRUE if r.PA_Stars>=2 else FALSE if maxstars<2 else UNKNOWN
    if r.PA_Signal!=TRUE:
        r.PA_Pass=r.PA_Signal;r.eligible=r.PA_Signal;r.status="REJECTED" if r.PA_Signal==FALSE else "UNKNOWN";return r
    # All legal paths calculated independently, no RR_best substitution.
    if (not finite(ctx.tick) or ctx.tick<=0 or ctx.tick_verified is not True
        or (ctx.obstacles_verified is not True and ctx.scoped_target_lane!="SYNTHETIC_SCOPED_PA_RULE_AUDIT_ONLY")):
        r.reasons.append("TICK_OR_NEAREST_OBSTACLE_UNVERIFIED");return r
    tick=ctx.tick
    eurh4=ctx.instrument.upper().replace("/","").replace("_","")=="EURUSD" and ctx.timeframe=="H4"
    buffer=.0005 if eurh4 else max(tick,.1*atr)
    target_buffer=max(tick,.05*atr)
    standard_stop=float(min(Lo,zone.zone_lower)-buffer if long else max(H,zone.zone_upper)+buffer)
    break_entry=float(H+tick if long else Lo-tick)
    zone_stop=float(zone.zone_lower-buffer if long else zone.zone_upper+buffer)
    zone_stop_ok=zone_stop<=Lo if long else zone_stop>=H
    e1_ref=ctx.path_references.get("E1")
    e1_intended=float(e1_ref.price) if e1_ref and finite(e1_ref.price) else None
    specs=[("E1","next_quote",e1_intended,standard_stop,None),
           ("E2","breakout",break_entry,standard_stop,None)]
    for m,mid in (("BODY", (sig["open"]+C)/2),("RANGE",(H+Lo)/2)):
        safe=mid<=zone.zone_lower-buffer if long else mid>=zone.zone_upper+buffer
        reason=None if safe and ctx.midpoint_structure_proven is True else "MIDPOINT_STRUCTURE_PROTECTION_UNPROVEN"
        specs.append((f"E3_{m}","breakout",break_entry,float(mid),reason))
    specs.append(("E4","breakout",break_entry,zone_stop,None if zone_stop_ok else "ZONE_STOP_DOES_NOT_PROTECT_SIGNAL_STRUCTURE"))
    for name,ratio in (("E5",.382),("E6",.5),("E7",.618)):
        specs.append((name,"limit",float(H-ratio*F if long else Lo+ratio*F),standard_stop,None))
    for path_id,entry_type,entry,stop,reject in specs:
        # Independently choose the first causal obstacle for each entry; a
        # shallower barrier cannot be skipped by a better theoretical entry.
        # E1 has no known actual entry until after the signal closes. Its
        # first obstacle is frozen at that close, not reselected using the
        # future first quote (which may already have crossed it).
        anchor=C if path_id=="E1" else entry
        path_barrier,path_barrier_status,path_verified,path_proof=_path_target(ctx,obstacles,path_id,d,anchor,atr,signal_cutoff,zone_id)
        r.evidence.setdefault("path_obstacle_search_origins",{})[path_id]=anchor
        path_ctx=copy(ctx);path_ctx.obstacles_verified=path_verified
        if ctx.scoped_targets is not None:
            r.evidence.setdefault("path_scoped_target_receipts",{})[path_id]={"verified":path_verified,"proof_id":path_proof}
        target=float(path_barrier.lower-target_buffer if long else path_barrier.upper+target_buffer) if path_barrier is not None else None
        r.evidence.setdefault("path_obstacles",{})[path_id]=asdict(path_barrier) if path_barrier else {"status":path_barrier_status}
        path=PAPath(path_id,entry_type,entry,stop,target,"WAIT_ENTRY","PLANNED")
        if reject is not None:path.status="INVALID";path.reason=reject;path.current_valid=FALSE
        else:_lifecycle(path,f,i,cutoff_idx,d,ctx,cutoff)
        path.score,path.score_detail,path.score_receipt=_score(d,zone,ctx,r.PA_Stars,touched,reaction,
            path.rr_net if path.rr_status=="VERIFIED" else None,path.status,cutoff_idx-i,r.K)
        path.common_pass=_common(path_ctx,r.A_pass,path,path.rr_net if path.rr_status=="VERIFIED" else None,r)
        # Scorable independent method evidence is separate from general
        # common/asset eligibility. A complete PA path may be TRUE while
        # Common_Pass=UNKNOWN (Chapter 32), never enter a formal rank then.
        ready=tri_and(r.A_pass,r.PA_Signal,path.current_valid,path_verified,
            path.rr_status=="VERIFIED" if path.rr_status!="UNKNOWN" else None,cutoff_idx-i<6)
        path.formal_score_ready=ready
        if path.status=="CURRENT" and path.rr_status=="VERIFIED":
            path.pa_pass=tri_and(r.PA_Signal,path.current_valid,path.score>=70 if ready==TRUE else None)
        else:
            path.pa_pass=FALSE if path.status in {"INVALID","EXPIRED","MISSED","COMPLETED","WAIT_ENTRY"} else UNKNOWN
        path.eligible=tri_and(path.common_pass,path.pa_pass)
        r.paths.append(path)
    # OCO is observation, not an extra entry or independently scored formal path.
    standard=next(p for p in r.paths if p.path_id=="E2")
    for name in ("E5","E6","E7"):
        limit=next(p for p in r.paths if p.path_id==name)
        p=PAPath(f"E8_{name}","oco_observation",None,None,None,"WAIT_ENTRY","HYPOTHETICAL_ONLY")
        trigger=[q for q in (standard,limit) if q.trigger_idx is not None]
        if len(trigger)==2 and trigger[0].trigger_idx==trigger[1].trigger_idx:
            p.status="PATH_UNKNOWN";p.reason="OCO_SAME_BAR_ORDER_UNVERIFIED"
        elif trigger:
            first=min(trigger,key=lambda q:q.trigger_idx)
            if first.status=="PATH_UNKNOWN":
                p.status="PATH_UNKNOWN";p.reason="FIRST_OCO_PATH_SEQUENCE_UNVERIFIED"
            else:
                p.status="OCO_OBSERVATION";p.reason=f"{first.path_id}_FIRST_CANCEL_OTHER"
        p.pa_pass=FALSE;p.eligible=FALSE
        r.paths.append(p)
    plans=[p.rr_plan for p in r.paths if p.rr_plan is not None and p.status not in {"INVALID","MISSED","EXPIRED","COMPLETED"}]
    r.RR_best=max(plans,default=None)
    eligibles=[p for p in r.paths if p.eligible==TRUE]
    eligible_pa=[p for p in r.paths if p.pa_pass==TRUE]
    ranking_pool=eligibles or eligible_pa or [p for p in r.paths if p.status=="CURRENT"]
    best=max(ranking_pool,key=lambda p:(p.score or -1,p.rr_net or -1,p.path_id),default=None)
    if best:
        r.best_current_path=best.path_id;r.PA_Observation_Score=best.score
        r.PA_Score=best.score if best.formal_score_ready==TRUE else None
        r.Common_Pass=best.common_pass
    elif r.paths:
        r.Common_Pass=UNKNOWN if any(p.common_pass==UNKNOWN for p in r.paths) else FALSE
    r.PA_Pass=TRUE if eligible_pa else UNKNOWN if any(p.pa_pass==UNKNOWN for p in r.paths) else FALSE
    r.eligible=TRUE if eligibles else UNKNOWN if any(p.eligible==UNKNOWN for p in r.paths) else FALSE
    r.status="ELIGIBLE" if eligibles else "UNKNOWN" if r.eligible==UNKNOWN else "WAIT_ENTRY" if any(p.status=="WAIT_ENTRY" for p in r.paths) else "NO_CURRENT_PATH"
    # PA+ enhancement confirmed only on observed consecutive closes (first 3 bars).
    enhancement_e,enhancement_idx=pa_plus_confirmation_e(f,d,i,cutoff_idx,H,Lo)
    r.evidence["PA_plus_e_confirmation_time"]=None if enhancement_idx is None else str(f.index[enhancement_idx])
    rr_best_current=best.rr_net if best and best.rr_status=="VERIFIED" else None
    plus={"a":tri_and(r.K["K1"],r.K["K3"]),"b":r.K["K2"],"c":tri(ctx.timeframe in {"MN","W1"}),
          "d":r.K["K4"],"e":enhancement_e,
          "f":tri(None if rr_best_current is None else rr_best_current>=2)}
    r.PA_plus_checks=plus
    stars=sum(v==TRUE for v in plus.values()); possible=stars+sum(v==UNKNOWN for v in plus.values())
    r.PA_plus=tri_and(r.PA_Pass,plus["e"],plus["f"],True if stars>=3 else False if possible<3 else None)
    return r
