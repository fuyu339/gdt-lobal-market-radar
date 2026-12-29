"""Causal, immutable horizontal price zones (v4.2-V chapter 10).

A snapshot at history[i] is available only AFTER bar i has closed.
Signal evaluation at bar i must use history[i-1] for a pre-existing zone.
A zone object is frozen geometry; keep that object (and its identifying
fields) in each event, rather than replacing its bounds on future bars.
See notes.md for interpretation choices where the specification is silent.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import combinations
from hashlib import sha256
from typing import Literal, Sequence

import numpy as np
import pandas as pd

from src.indicators import compute_indicators, _check_frame, _numeric

Kind = Literal["support", "resistance"]
__all__ = ["Pivot", "Zone", "confirmed_pivots", "build_zone_history", "select_zone"]


@dataclass(frozen=True)
class Pivot:
    kind: Kind
    anchor_idx: int
    anchor_date: object
    price: float
    confirmed_idx: int
    confirmed_at: object


@dataclass(frozen=True)
class Zone:
    zone_id: int | str
    kind: Kind
    zone_lower: float
    zone_upper: float
    anchor_indices: tuple[int, int]
    anchor_dates: tuple[object, object]
    confirmed_idx: int
    confirmed_at: object
    created_idx: int
    created_at: object
    zone_version: int = 1
    test_count: int = 2
    invalidated_idx: int | None = None
    invalidated_at: object | None = None
    atr20_at_creation: float | None = None
    state: str = "INTACT"
    threshold_eligible: bool = True
    within_window: bool = True
    breakout_idx: int | None = None
    breakout_buffer: float | None = None
    invalid_buffer: float | None = None
    breakout_target: float | None = None
    breakout_target_zone_id: str | None = None
    breakout_phase: str = "NONE"
    source_zone_id: str | None = None

    @property
    def active(self) -> bool:
        return self.invalidated_idx is None and self.state == "INTACT" and self.threshold_eligible and self.within_window

    @property
    def is_active(self) -> bool:
        return self.active

    @property
    def lower(self) -> float:
        return self.zone_lower

    @property
    def upper(self) -> float:
        return self.zone_upper

    @property
    def width(self) -> float:
        return self.zone_upper - self.zone_lower

    def touches(self, low: float, high: float) -> bool:
        """True on inclusive bar range overlap, with no close information."""
        return bool(np.isfinite(low) and np.isfinite(high) and low <= self.zone_upper and high >= self.zone_lower)


def confirmed_pivots(frame: pd.DataFrame, left: int = 2, right: int = 2) -> list[Pivot]:
    """Return confirmed pivots, ordered by first available confirmation.

    Exact equality in a consecutive plateau is handled by choosing its
    last bar as anchor, comparing against left bars before the plateau,
    and right bars after its end. Nonconsecutive equal highs/lows fail the
    strict inequality test. No event exists before anchor + right.
    """
    _check_frame(frame)
    if not isinstance(left, (int, np.integer)) or not isinstance(right, (int, np.integer)) or min(left, right) < 1:
        raise ValueError("left and right must be positive integers")
    arrays = {kind: _numeric(frame[col]).to_numpy() for kind, col in (("support", "low"), ("resistance", "high"))}
    events = []
    for confirmation in range(left + right, len(frame)):
        i = confirmation - right
        for kind, values in arrays.items():
            p = values[i]
            if not np.isfinite(p):
                continue
            start = i
            while start > 0 and values[start - 1] == p:
                start -= 1
            if start < left:
                continue
            neighbors = np.concatenate((values[start - left : start], values[i + 1 : confirmation + 1]))
            if not np.isfinite(neighbors).all():
                continue
            qualifies = (p < neighbors).all() if kind == "support" else (p > neighbors).all()
            if qualifies:
                events.append(Pivot(kind, i, frame.index[i], float(p), confirmation, frame.index[confirmation]))
    return events


def zone_identity(instrument_id, timeframe, kind, anchors, version):
    key = "|".join((str(instrument_id), str(timeframe), kind, *(str(a) for a in anchors), str(version)))
    return sha256(key.encode()).hexdigest()[:24]


def round_price(price, tick, upward):
    from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
    if tick <= 0:
        return float(price)
    step = Decimal(str(tick))
    units = Decimal(str(price)) / step
    # Arithmetic with floats can be a few ulps from an exact price step.
    nearest = units.to_integral_value()
    if abs(units - nearest) < Decimal("1e-10"):
        units = nearest
    return float(units.to_integral_value(rounding=ROUND_CEILING if upward else ROUND_FLOOR) * step)


def obstacle_eligible(z):
    return (getattr(z, "state", "INTACT") in ("INTACT", "BROKEN")
            and z.invalidated_idx is None and getattr(z, "threshold_eligible", True)
            and getattr(z,"within_window",True))


def first_obstacle(zones, direction, entry, tick, atr, excluded=None):
    """Select the actual closest near face, including an entry-overlap barrier."""
    kind = "resistance" if direction == "long" else "support"
    candidates=[]
    for z in zones:
        if (z.kind != kind or not obstacle_eligible(z) or
                (excluded is not None and z.zone_id == excluded.zone_id)):
            continue
        if direction == "long":
            if z.zone_upper < entry: continue
            distance=max(0., z.zone_lower-entry)
        else:
            if z.zone_lower > entry: continue
            distance=max(0., entry-z.zone_upper)
        if distance <= 4*atr:
            candidates.append((distance,-z.test_count,-z.confirmed_idx,z.zone_upper-z.zone_lower,str(z.zone_id),z))
    if not candidates: return None,None
    z=min(candidates,key=lambda x:x[:-1])[-1]
    buffer=max(tick,.05*atr)
    target=round_price(z.zone_lower-buffer if direction=="long" else z.zone_upper+buffer,tick,direction=="short")
    if (direction=="long" and target<=entry) or (direction=="short" and target>=entry):
        return z,None
    return z,target


def _advance(z, i, at, o, h, l, c, atr, tick, invalidate_atr, prior):
    """Closed-bar transition, independent of which strategy is enabled."""
    if not all(np.isfinite(x) for x in (o,h,l,c)) or l>min(o,c) or h<max(o,c) or h<l:
        return replace(z,threshold_eligible=False,breakout_phase="CANCELLED" if z.breakout_phase=="WAITING" else z.breakout_phase),False
    usable_atr=np.isfinite(atr) and atr>0 and max(tick,.10*atr)<invalidate_atr*atr
    z=replace(z,threshold_eligible=bool(usable_atr))
    up=z.kind=="resistance"; direction="long" if up else "short"
    returned=c<z.zone_lower if up else c>z.zone_upper
    phase=z.breakout_phase
    # While waiting, the thresholds are immutable. INVALID role does not cancel GB0.
    if phase=="WAITING":
        oldI=z.invalid_buffer
        breached=c>=z.zone_upper+oldI if up else c<=z.zone_lower-oldI
        if breached and z.invalidated_idx is None:
            z=replace(z,state="INVALID",invalidated_idx=i,invalidated_at=at)
        elapsed=i-z.breakout_idx
        target_hit=h>=z.breakout_target if up else l<=z.breakout_target
        touched=z.touches(l,h)
        holds=(c>o and c>z.zone_upper) if up else (c<o and c<z.zone_lower)
        if returned or target_hit or elapsed>6:
            z=replace(z,breakout_phase="CANCELLED")
        elif touched and holds:
            return replace(z,breakout_phase="CONFIRMED"),True
        elif elapsed==6:
            z=replace(z,breakout_phase="CANCELLED")
        if z.breakout_phase=="CANCELLED" and z.invalidated_idx is None and returned:
            z=replace(z,state="INTACT")
        return z,False
    if z.invalidated_idx is not None or not usable_atr or not z.within_window:
        return z,False
    B=max(tick,.10*atr); I=invalidate_atr*atr
    breached=c>=z.zone_upper+I if up else c<=z.zone_lower-I
    crossed=c>=z.zone_upper+B if up else c<=z.zone_lower-B
    if z.state=="INTACT" and crossed:
        tz,target=first_obstacle(prior,direction,c,tick,atr,excluded=z)
        target_hit=(target is None or (h>=target if up else l<=target))
        z=replace(z,state="INVALID" if breached else "BROKEN",
                  invalidated_idx=i if breached else None,invalidated_at=at if breached else None,
                  breakout_idx=i,breakout_buffer=B,invalid_buffer=I,breakout_target=target,
                  breakout_target_zone_id=None if tz is None else str(tz.zone_id),
                  breakout_phase="CANCELLED" if target_hit else "WAITING")
    elif z.state=="BROKEN":
        if breached:
            z=replace(z,state="INVALID",invalidated_idx=i,invalidated_at=at)
        elif z.breakout_phase=="CANCELLED" and returned:
            z=replace(z,state="INTACT")
    return z,False


def build_zone_history(
    frame: pd.DataFrame,
    indicators: pd.DataFrame | None = None,
    *,
    window: int = 120,
    min_anchor_gap: int = 5,
    max_anchor_distance_atr: float = 0.5,
    max_width_atr: float = 1.0,
    edge_buffer_atr: float = 0.1,
    invalidate_atr: float = 0.5,
    tick: float = 0.0,
    tick_by_bar=None,
    instrument_id: str = "UNBOUND_FIXTURE",
    timeframe: str = "D1",
) -> list[tuple[Zone, ...]]:
    """Create immutable snapshots of zones known at each close.

    A pair can first qualify at/after the later pivot's confirmation,
    using ATR20 available at that close. Its geometry never changes after
    creation. Invalidation uses the prior-bar ATR20, strictly outside the
    boundary by 0.5 ATR (or configured threshold). Expired pairs leave the
    rolling 120-bar snapshots; invalidated pairs within the window are
    still included for breakout research. Frozen earlier objects remain
    available to caller-owned events.
    """
    _check_frame(frame)
    if not isinstance(window, (int, np.integer)) or not isinstance(min_anchor_gap, (int, np.integer)):
        raise ValueError("window and min_anchor_gap must be integers")
    if window < 1 or min_anchor_gap < 1:
        raise ValueError("window and min_anchor_gap must be positive")
    if any(not np.isfinite(p) or p < 0 for p in (max_anchor_distance_atr, max_width_atr, edge_buffer_atr, invalidate_atr)):
        raise ValueError("ATR multipliers must be finite and nonnegative")
    if indicators is None:
        indicators = compute_indicators(frame)
    elif not indicators.index.equals(frame.index):
        raise ValueError("indicators and OHLC index must match exactly")
    missing = {"atr20", "atr20_prev"} - set(indicators.columns)
    if missing:
        raise ValueError(f"Missing indicator columns: {sorted(missing)}")
    atrs = _numeric(indicators["atr20"]).to_numpy()
    prev_atrs = _numeric(indicators["atr20_prev"]).to_numpy()
    low, high, close, op = (_numeric(frame[col]).to_numpy() for col in ("low", "high", "close", "open"))
    events = confirmed_pivots(frame)
    by_confirmation: dict[int, list[Pivot]] = {}
    for p in events:
        by_confirmation.setdefault(p.confirmed_idx, []).append(p)
    pivots: list[Pivot] = []
    # Frozen pairs are tracked within the rolling window; a pair can never
    # return once its older anchor expires. Invalidation is permanent.
    pair_ids: dict[tuple[Kind, int, int], int] = {}
    zones: dict[int, Zone] = {}
    touched_last: dict[int, bool] = {}
    history: list[tuple[Zone, ...]] = []
    if not np.isfinite(tick) or tick < 0:
        raise ValueError("tick must be nonnegative and finite")
    ticks = None if tick_by_bar is None else np.asarray(tick_by_bar, dtype=float)
    if ticks is not None and (ticks.shape != (len(frame),) or
            not np.all(np.isfinite(ticks)) or np.any(ticks <= 0)):
        raise ValueError("tick_by_bar must contain one positive finite causal tick per completed bar")

    for i in range(len(frame)):
        step = tick if ticks is None else float(ticks[i])
        cutoff = max(0, i - window + 1)
        prior = tuple(z for z in zones.values() if z.anchor_indices[0] >= cutoff)
        pivots = [p for p in pivots if p.anchor_idx >= cutoff]
        pivots.extend(p for p in by_confirmation.get(i, ()) if p.anchor_idx >= cutoff)
        for zone_id,z in list(zones.items()):
            if z.anchor_indices[0] < cutoff and z.breakout_phase=="WAITING":
                zones[zone_id]=replace(z,within_window=False)
        expired = [zone_id for zone_id, z in zones.items() if z.anchor_indices[0] < cutoff and z.breakout_phase!="WAITING"]
        for zone_id in expired:
            z = zones.pop(zone_id)
            touched_last.pop(zone_id, None)
            if pair_ids.get((z.kind, *z.anchor_indices)) == zone_id:
                pair_ids.pop((z.kind, *z.anchor_indices), None)

        atr = atrs[i]
        if np.isfinite(atr) and atr > 0:
            # Stable pair ordering ensures reproducible IDs, including ties.
            for kind in ("support", "resistance"):
                candidates = [p for p in pivots if p.kind == kind]
                for p, q in combinations(candidates, 2):
                    key = (kind, p.anchor_idx, q.anchor_idx)
                    if key in pair_ids or q.confirmed_idx != i or q.anchor_idx - p.anchor_idx < min_anchor_gap:
                        continue
                    if abs(p.price - q.price) > max_anchor_distance_atr * atr:
                        continue
                    lower = min(p.price, q.price) - edge_buffer_atr * atr
                    upper = max(p.price, q.price) + edge_buffer_atr * atr
                    if upper - lower > max_width_atr * atr:
                        continue
                    ident=zone_identity(instrument_id,timeframe,kind,(p.anchor_date,q.anchor_date),1)
                    # Count only completed, discontinuous touch/leave episodes in the known prefix.
                    touches=(low[p.anchor_idx:i+1]<=upper)&(high[p.anchor_idx:i+1]>=lower)
                    tests=int(np.sum(touches[:-1] & ~touches[1:]))
                    z = Zone(ident, kind, lower, upper, (p.anchor_idx, q.anchor_idx),
                             (p.anchor_date, q.anchor_date), q.confirmed_idx, q.confirmed_at,
                             i, frame.index[i], test_count=tests, atr20_at_creation=float(atr))
                    pair_ids[key] = ident
                    zones[ident] = z
                    touched_last[ident] = bool(touches[-1])
        atr_prev=prev_atrs[i]
        conversions=[]
        for zone_id,z in list(zones.items()):
            touched=z.touches(low[i],high[i])
            if z.within_window and i>z.created_idx and touched_last[zone_id] and not touched:
                z=replace(z,test_count=z.test_count+1)
            touched_last[zone_id]=touched
            if i>z.created_idx:
                z,converted=_advance(z,i,frame.index[i],op[i],high[i],low[i],close[i],atr_prev,step,invalidate_atr,prior)
                if converted and z.within_window:
                    newkind="support" if z.kind=="resistance" else "resistance"
                    version=z.zone_version+1
                    ident=zone_identity(instrument_id,timeframe,newkind,z.anchor_dates,version)
                    child=Zone(ident,newkind,z.lower,z.upper,z.anchor_indices,z.anchor_dates,i,frame.index[i],
                               i,frame.index[i],zone_version=version,test_count=0,
                               atr20_at_creation=z.atr20_at_creation,source_zone_id=str(z.zone_id))
                    conversions.append(child)
            zones[zone_id]=z
        for z in conversions:
            if z.zone_id not in zones:
                zones[z.zone_id]=z;touched_last[z.zone_id]=True
        history.append(tuple(zones.values()))
    return history


def select_zone(
    zones: Sequence[Zone],
    price: float,
    kind: Kind,
    active_only: bool = True,
    *,
    include_containing: bool = False,
) -> Zone | None:
    """Nearest same-kind zone on the correct side of price.

    By default support must be wholly at/below price and resistance
    wholly at/above. Set include_containing=True to allow a zone enclosing
    the observed price (distance zero). Ties: more tests, latest pivot
    confirmation, narrower width, smallest stable ID.
    """
    if kind not in ("support", "resistance"):
        raise ValueError("kind must be support or resistance")
    if not np.isfinite(price):
        return None
    candidates = []
    for z in zones:
        if z.kind != kind or (active_only and not z.active):
            continue
        if kind == "support":
            valid = z.zone_upper <= price or (include_containing and z.zone_lower <= price)
            distance = max(0.0, price - z.zone_upper)
        else:
            valid = z.zone_lower >= price or (include_containing and z.zone_upper >= price)
            distance = max(0.0, z.zone_lower - price)
        if valid:
            candidates.append((distance, -z.test_count, -z.confirmed_idx, z.width, z.zone_id, z))
    # Explicit key avoids comparing Zone instances in a degenerate tie.
    return min(candidates, key=lambda item: item[:-1])[-1] if candidates else None
