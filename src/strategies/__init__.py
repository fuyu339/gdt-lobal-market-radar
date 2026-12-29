"""Causal signal scanner for the independent v4.2-V baseline strategies.

Bar indices are zero-based positions, not DataFrame labels. Candidate prices
and zone metadata are frozen; intended next-open entry is *only* an estimate,
not a fill. Execution must re-evaluate net RR and all gap/target rules at fill.
Assumptions for ambiguities:
 - Zone selection uses the closest eligible level relative to the pre-signal
   close. Equality at its near edge is allowed; touch includes interval edges.
 - For engulfing both bars define extrema; if only the first touches a zone,
   it must be known before that first bar. If both patterns apply, one event
   per direction is generated, preferring an eligible engulfing then pinbar.
 - For GB0 freeze the next obstacle at breakout (using prior-bar confirmed
   zones), cancel if touched while awaiting retest. A breakout needs the first
   close through the threshold (no repeated signal merely staying beyond it).
 - No data at or after an invalid/incomplete bar can influence new signals;
   the remainder is explicitly blocked until data continuity is repaired.
 - No ADX, strict monotonicity, half-candle confirmation or score in baselines.
"""
from dataclasses import dataclass, asdict, field
from math import isfinite
from numbers import Integral
from typing import Any
from src.patterns import valid_bar, pinbar, engulfing
from src.structure import first_obstacle, round_price


@dataclass(frozen=True)
class Candidate:
    strategy: str
    direction: str
    signal_idx: int
    signal_time: str
    entry_type: str
    intended_entry: float
    stop: float
    target: float
    expiry_bars: int
    max_hold_bars: int
    zone_id: str
    zone_version: Any
    zone_lower: float
    zone_upper: float
    anchor_dates: tuple
    confirmed_at: str
    created_at: str
    reference_target_zone_id: str
    rr_net_expected: float | None
    breakout_idx: int | None
    pattern: str
    reference_target_zone_version: Any
    reference_target_zone_lower: float
    reference_target_zone_upper: float

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class SignalEvent:
    strategy: str
    direction: str
    bar_idx: int
    status: str
    reason: str
    zone_id: str | None = None
    breakout_idx: int | None = None
    metadata: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)


@dataclass
class ScanResult:
    candidates: list[Candidate] = field(default_factory=list)
    events: list[SignalEvent] = field(default_factory=list)

    def to_dict(self):
        return {"candidates": [c.to_dict() for c in self.candidates],
                "events": [e.to_dict() for e in self.events]}


@dataclass(frozen=True)
class Breakout:
    direction: str
    zone: Any
    target_zone: Any
    target: float
    start_idx: int
    breakout_buffer: float
    invalid_buffer: float


def _valid_prior(zones, bar_idx):
    """Even a malformed supplied history cannot introduce a later confirmation."""
    return [z for z in zones if z.confirmed_idx < bar_idx and z.created_idx < bar_idx
            and (z.invalidated_idx is None or z.invalidated_idx >= bar_idx)]


def _sort(z, price):
    distance = max(0., z.zone_lower - price, price - z.zone_upper)
    try:
        zone_tie = (0, int(z.zone_id))
    except (ValueError, TypeError):
        zone_tie = (1, str(z.zone_id))
    return distance, -z.test_count, -z.confirmed_idx, z.zone_upper-z.zone_lower, zone_tie


def _intact(z):
    return (getattr(z,"state","INTACT")=="INTACT" and z.invalidated_idx is None and getattr(z,"threshold_eligible",True) and getattr(z,"within_window",True))


def _level(zones, kind, reference, low=None, high=None):
    eligible = [z for z in zones if z.kind == kind and _intact(z) and
                (z.zone_lower <= reference if kind == "support" else z.zone_upper >= reference)]
    z=min(eligible,key=lambda z:_sort(z,reference),default=None)
    # Select the nearest eligible role before touch validation, not a farther
    # level because the nearest was jumped over.
    if z is not None and low is not None and not (low<=z.zone_upper and high>=z.zone_lower):
        return None
    return z


def _obstacle(zones, direction, entry, tick, atr, excluded=None):
    return first_obstacle(zones,direction,entry,tick,atr,excluded=excluded)


def _rr(direction, entry, stop, target, cost_win, cost_loss):
    if direction == "long":
        reward, risk = target-entry, entry-stop
    else:
        reward, risk = entry-target, stop-entry
    if risk <= 0 or reward <= 0:
        return None
    return (reward-cost_win)/(risk+cost_loss)


def _cost_at(cost, entry):
    value = float(cost(entry) if callable(cost) else cost)
    if value < 0 or not isfinite(value):
        raise ValueError("cost must be non-negative and finite")
    return value


def scan_signals(frame, tick, cost_win=0.0, cost_loss=0.0, *,
                 strategies=("PA0","GR0","GB0"), indicators=None, zone_history=None,
                 min_rr=1.5, setup_start_idx=1, count_only=False,
                 instrument_id="UNBOUND_FIXTURE", timeframe="D1", zone_window=120,
                 tick_by_bar=None):
    """Scan completed bars. If no is_closed column, caller must supply only validated closed bars.

    Cost arguments are absolute quote-unit round-trip amounts, or functions of the
    intended entry for proportional costs. Price units must be consistent.

    setup_start_idx resets all setup state at the segment boundary while
    preserving causal warm-up history for indicators, levels and patterns.
    A GB0 pending breakout before this index cannot suppress a fresh
    breakout in the independent evaluation segment.
    """
    if not isinstance(setup_start_idx, Integral) or isinstance(setup_start_idx, bool) or setup_start_idx < 1:
        raise ValueError("setup_start_idx must be an integer >= 1")
    if not isfinite(float(tick)) or tick <= 0 or not isfinite(float(min_rr)) or min_rr <= 0:
        raise ValueError("tick and min_rr must be positive and finite")
    ticks = None
    if tick_by_bar is not None:
        # Only the pure-count path currently has an ETF causal-scale adapter;
        # the legacy execution path must never use adjusted-price geometry.
        if not count_only:
            raise ValueError("dynamic technical ticks require count_only; raw execution adapter pending")
        ticks = tuple(float(x) for x in tick_by_bar)
        if len(ticks)!=len(frame) or not all(isfinite(x) and x>0 for x in ticks):
            raise ValueError("tick_by_bar must be positive, finite and bar-aligned")
    if set(strategies) - {"PA0","GR0","GB0"}:
        raise ValueError("unknown strategy")
    if not frame.index.is_monotonic_increasing or not frame.index.is_unique:
        raise ValueError("frame index must be unique and chronological")
    if not {"open","high","low","close"}.issubset(frame.columns):
        raise ValueError("frame requires open high low close")
    result = ScanResult()
    blocked = False
    count = len(frame)
    for i, (_, row) in enumerate(frame.iterrows()):
        if not valid_bar(row):
            if not blocked:
                count = i
            blocked = True
            for strat in strategies:
                result.events.append(SignalEvent(strat,"both",i,"REJECTED","INVALID_OR_INCOMPLETE_BAR"))
        elif blocked:
            for strat in strategies:
                result.events.append(SignalEvent(strat,"both",i,"BLOCKED","DATA_CONTINUITY_NOT_VERIFIED"))
    f=frame.iloc[:count]
    if len(f) < 2:
        return result
    if indicators is None:
        from src.indicators import compute_indicators
        indicators = compute_indicators(f)
    else:
        indicators = indicators.iloc[:count]
        if not indicators.index.equals(f.index):
            raise ValueError("indicator index must match OHLC prefix")
    if zone_history is None:
        from src.structure import build_zone_history
        zone_history = build_zone_history(f, indicators=indicators,tick=tick,tick_by_bar=None if ticks is None else ticks[:count],instrument_id=instrument_id,timeframe=timeframe,window=zone_window)
    if len(zone_history) < len(f) or len(indicators) < len(f):
        raise ValueError("indicator and zone snapshots must cover all usable bars")

    pending = []
    # Injected fixture histories may omit explicit state; retain pause identity.
    paused = set()

    def event(strat,d,i,status,reason,z=None,b=None,**metadata):
        result.events.append(SignalEvent(strat,d,i,status,reason,None if z is None else str(z.zone_id),b,metadata))

    def make(strat,d,i,z,tz,target,atr,sl,sh,pattern,b=None):
        row=f.iloc[i]
        estimate=round_price(float(row.close) if strat != "PA0" else float(sh+tick if d=="long" else sl-tick),tick,d=="long")
        buffer=max(tick,0.10*atr)
        stop=round_price(float(min(z.zone_lower,sl)-buffer if d=="long" else max(z.zone_upper,sh)+buffer),tick,d=="short")
        if target is None or tz is None:
            event(strat,d,i,"REJECTED","NEAREST_TARGET_OVERLAPS_ENTRY" if tz is not None else "NO_VERIFIABLE_TARGET",z,b)
            return
        if stop <= 0 or target <= 0 or estimate <= 0:
            event(strat,d,i,"REJECTED","INVALID_PRICE_BOUNDARY",z,b)
            return
        if not ((stop<estimate<target) if d=="long" else (target<estimate<stop)):
            event(strat,d,i,"REJECTED","INVALID_DIRECTIONAL_BOUNDARY",z,b)
            return
        rr=None
        if not count_only:
            rr=_rr(d,estimate,stop,target,_cost_at(cost_win,estimate),_cost_at(cost_loss,estimate))
            if rr is None:
                event(strat,d,i,"REJECTED","INVALID_DIRECTIONAL_BOUNDARY",z,b)
                return
            if rr < min_rr:
                event(strat,d,i,"REJECTED","NET_RR_BELOW_THRESHOLD",z,b,rr_net_expected=rr)
                return
        c=Candidate(strat,d,i,str(f.index[i]),"breakout" if strat=="PA0" else "next_open",
                    estimate, stop, target, 3 if strat=="PA0" else 1, 20,
                    str(z.zone_id), z.zone_version, float(z.zone_lower),float(z.zone_upper),
                    tuple(str(a) for a in z.anchor_dates),str(z.confirmed_at),str(z.created_at),
                    str(tz.zone_id),None if rr is None else float(rr),b,pattern,tz.zone_version,float(tz.zone_lower),float(tz.zone_upper))
        result.candidates.append(c)
        event(strat,d,i,"GEOMETRY_ONLY" if count_only else "QUALIFIED","RR_UNKNOWN_NOT_COMPUTED" if count_only else "ORDER_CANDIDATE",z,b,**({} if count_only else {"rr_net_expected":rr}))

    for i in range(setup_start_idx,len(f)):
        if ticks is not None:
            tick = ticks[i]
        row=f.iloc[i]; prev=f.iloc[i-1]
        o,h,l,c=(float(row[k]) for k in ("open","high","low","close"))
        pc=float(prev.close)
        try:
            atr=float(indicators.iloc[i]["atr20_prev"])
        except (ValueError,TypeError):
            atr=float("nan")
        known = [z for z in _valid_prior(zone_history[i-1],i)
                 if getattr(z,'anchor_indices',(i,i))[0]>=max(0,i-zone_window+1)]
        if isfinite(atr) and atr>0:
            for z in known:
                wrong=(c<z.zone_lower if z.kind=="resistance" else c>z.zone_upper)
                if wrong and not any(p.zone.zone_id==z.zone_id for p in pending):
                    paused.discard(z.zone_id)
        eligible_known=[z for z in known if _intact(z) and z.zone_id not in paused]

        # Existing GB breakouts progress before evaluating fresh ones.
        remaining=[]
        for b in pending:
            z,d=b.zone,b.direction
            touched=(l<=z.zone_upper and h>=z.zone_lower)
            if i-b.start_idx > 6:
                event("GB0",d,i,"CANCELLED","RETEST_TIMEOUT",z,b.start_idx)
                continue
            if (d=="long" and c<z.zone_lower) or (d=="short" and c>z.zone_upper):
                event("GB0",d,i,"CANCELLED","CLOSE_WRONG_SIDE",z,b.start_idx)
                continue
            if (d=="long" and h>=b.target) or (d=="short" and l<=b.target):
                event("GB0",d,i,"MISSED","TARGET_TOUCHED_BEFORE_ENTRY",z,b.start_idx)
                continue
            holds=(d=="long" and c>o and c>z.zone_upper or d=="short" and c<o and c<z.zone_lower)
            if touched and holds:
                if not isfinite(atr) or atr<=0:
                    event("GB0",d,i,"CANCELLED","ATR_UNAVAILABLE_AT_RETEST",z,b.start_idx)
                    continue
                event("GB0",d,i,"CONFIRMED","RETEST_COMPLETED",z,b.start_idx)
                make("GB0",d,i,z,b.target_zone,b.target,atr,l,h,"retest",b.start_idx)
            elif i-b.start_idx == 6:
                event("GB0",d,i,"CANCELLED","RETEST_TIMEOUT",z,b.start_idx)
            else:
                event("GB0",d,i,"WAITING_RETEST","NO_QUALIFYING_RETEST_YET",z,b.start_idx)
                remaining.append(b)
        pending=remaining

        if not isfinite(atr) or atr<=0 or max(tick,.10*atr)>=.50*atr:
            for strat in strategies:
                event(strat,"both",i,"REJECTED","ATR_UNAVAILABLE")
            continue

        for d,kind in (("long","support"),("short","resistance")):
            # Price-action baseline.
            if "PA0" in strategies:
                pa_pin=pinbar(row,d)
                pa_eng=engulfing(prev,row,d)
                if not pa_pin and not pa_eng:
                    event("PA0",d,i,"REJECTED","NO_PATTERN")
                else:
                    z=None; pattern=None; sl=l; sh=h
                    if pa_eng and i>=2:
                        lo=min(l,float(prev.low)); hi=max(h,float(prev.high))
                        # Every engulfing level must exist before the first constituent.
                        prior2=[z for z in _valid_prior(zone_history[i-2],i-1)
                                if getattr(z,'anchor_indices',(i,i))[0]>=max(0,i-zone_window)]
                        z=_level(prior2,kind,float(f.iloc[i-2].close),lo,hi)
                        if z is not None and not any(k.zone_id==z.zone_id and
                                 k.zone_version==z.zone_version for k in eligible_known):
                            z=None
                        # Actual either constituent touches the level (no gap bridge).
                        if z is not None and not ((l<=z.zone_upper and h>=z.zone_lower) or
                                (float(prev.low)<=z.zone_upper and float(prev.high)>=z.zone_lower)):
                            z=None
                        if z is not None:
                            pattern="engulfing"; sl=lo; sh=hi
                    if z is None and pa_pin:
                        z=_level(eligible_known,kind,pc,l,h)
                        if z is not None:
                            pattern="pinbar"; sl=l; sh=h
                    if z is None:
                        event("PA0",d,i,"REJECTED","NO_PRIOR_TOUCHED_ZONE")
                    else:
                        # Reject a reversal signal that closes beyond the zone invalidation threshold (§10.5).
                        invalid=(d=="long" and c<=z.zone_lower-max(tick,.10*atr) or
                                 d=="short" and c>=z.zone_upper+max(tick,.10*atr))
                        if invalid:
                            event("PA0",d,i,"REJECTED","ZONE_BROKEN_ON_SIGNAL",z)
                        else:
                            intended=round_price(sh+tick if d=="long" else sl-tick,tick,d=="long")
                            tz,target=_obstacle(known,d,intended,tick,atr)
                            make("PA0",d,i,z,tz,target,atr,sl,sh,pattern)

            if "GR0" in strategies:
                z=_level(eligible_known,kind,pc,l,h)
                if z is None:
                    event("GR0",d,i,"REJECTED","NO_PRIOR_TOUCHED_ZONE")
                elif not (d=="long" and c>o and c>z.zone_upper or d=="short" and c<o and c<z.zone_lower):
                    event("GR0",d,i,"REJECTED","NO_GUARD_CONFIRMATION",z)
                else:
                    tz,target=_obstacle(known,d,c,tick,atr)
                    make("GR0",d,i,z,tz,target,atr,l,h,"guard")

            if "GB0" not in strategies:
                continue
            breakout_kind="resistance" if d=="long" else "support"
            threshold=max(tick,0.10*atr)
            crossed=[z for z in eligible_known if z.kind==breakout_kind and
                     (c>=z.zone_upper+threshold if d=="long" else c<=z.zone_lower-threshold)]
            if not crossed:
                event("GB0",d,i,"REJECTED","NO_PRIOR_ZONE_BREAKOUT")
                continue
            z=min(crossed,key=lambda z:_sort(z,pc))
            paused.add(z.zone_id)
            if any(p.zone.zone_id==z.zone_id and p.direction==d for p in pending):
                event("GB0",d,i,"REJECTED","BREAKOUT_ALREADY_PENDING",z)
                continue
            tz,target=_obstacle(known,d,c,tick,atr,excluded=z)
            if tz is None or target is None:
                event("GB0",d,i,"REJECTED","NO_VERIFIABLE_TARGET",z)
                continue
            if target<=0 or (d=="long" and h>=target) or (d=="short" and l<=target):
                event("GB0",d,i,"MISSED","TARGET_TOUCHED_AT_BREAKOUT",z)
                continue
            pending.append(Breakout(d,z,tz,target,i,threshold,.50*atr))
            event("GB0",d,i,"WAITING_RETEST","BREAKOUT_CONFIRMED",z,i)
    # Terminal status is distinctly open/incomplete, not a fabricated timeout.
    for b in pending:
        if count < len(frame):
            event("GB0",b.direction,count,"CANCELLED","DECISIVE_DATA_MISSING",b.zone,b.start_idx)
        else:
            event("GB0",b.direction,len(f)-1,"OPEN_AT_DATA_END","RETEST_NOT_YET_OBSERVED",b.zone,b.start_idx)
    return result
