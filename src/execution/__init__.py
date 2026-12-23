"""Causal single-order OHLC research simulator for v4.2-V.

Never submits actual orders. Results are per unit of quote currency, not a
portfolio equity curve. Input is a validated, chronologically sorted frame
of *completed* bars (open/high/low/close). If is_closed exists, incomplete
bars stop the simulation. Index fields in results are integer positions.

The engine starts at signal_index + 1; signals must have frozen stop/target
and any estimated entry at signal close. Actual fills must be rechecked for
net RR before a trade can enter. A next_open requires no evidence from the
rest of that bar to fill. Gaps through target before entry are MISSED.
Conservative/optimistic are OHLC path bounds, not claims of real execution.

Model assumptions (recorded before running): fixed protective stop is a
market exit, target is a limit exit at the original target (no favorable gap
improvement). Adverse market/stop entry/exit slippage can be configured
separately; default zero because the spec's fixed round-trip costs are
already a research assumption. Cost scale depends on actual entry, all
costs booked on exit. Same-bar entry+stop for an intrabar breakout has
ambiguous sequencing (stop may precede the fill); conservative assumes
stop after entry, optimistic ignores that stop unless later established.
For an intrabar limit entry whose bar also contains a target, conservative
marks MISSED if that is worse than filling and exiting at target; if the
bar also reaches the protective stop, conservative assumes fill then stop.
Optimistic assumes fill then target. A known open at/beyond target is MISSED. Path bounds require lower-timeframe data
before they can be considered verified. Limit touch fills are only a
model; configurable crossing of one tick is the more conservative fill.

A time exit occurs at the open of bar AFTER max_hold_bars including the
entry bar. ETF trading is blocked unless its actual rules, raw tradable
price/corporate-action conversion, and price-limit/availability modeling
are explicitly verified by the caller. T+1 sell prohibition is respected;
a stop that is touched while the sale is prohibited becomes a pending
market exit at the first permitted opening quote. A target touched while
selling is prohibited is not awarded. If an entry/exit_allowed column
marks a halt/limit, no fill is assumed. The closed-bar price feed, market
rules, actual historical costs and adjustment verification are external
validation requirements. No portfolio financing or short-selling claims.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from math import isfinite
from numbers import Real
import numpy as np
from pathlib import Path
import json
from typing import Literal


@dataclass(frozen=True)
class CostModel:
    mode: Literal["absolute", "percentage"] = "absolute"
    value: float = 0.0
    multiplier: float = 1.0
    slippage: float = 0.0
    symbol: str = ""
    asset_class: str = "fx"

    def __post_init__(self):
        if self.mode not in {"absolute", "percentage"}:
            raise ValueError("Unknown cost mode")
        if not all(isfinite(x) and x >= 0 for x in (self.value, self.multiplier, self.slippage)):
            raise ValueError("Costs must be nonnegative and finite")

    def round_trip(self, entry: float) -> float:
        """Total assumed round-trip cost per instrument unit."""
        return self.value * self.multiplier * (abs(entry) if self.mode == "percentage" else 1.0)


def load_cost_model(symbol: str, multiplier: float = 1.0, slippage: float = 0.0,
                    config_path: str | Path | None = None) -> CostModel:
    """Load frozen baseline costs; accepts slash-less FX and ETF exchange suffixes."""
    path = Path(config_path) if config_path else Path(__file__).resolve().parents[2] / "config" / "costs.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    key = symbol.upper().replace("/", "").split(".")[0]
    for ticker, model in config["instruments"].items():
        if ticker.replace("/", "") == key:
            return CostModel(**model, multiplier=multiplier, slippage=slippage, symbol=ticker)
    raise ValueError(f"No documented research costs for {symbol}; do not assume zero")


@dataclass(frozen=True)
class OrderPlan:
    side: Literal["long", "short"]
    signal_index: int
    entry_type: Literal["next_open", "breakout", "limit"]
    entry_price: float | None
    stop: float
    target: float
    expiry_bars: int = 3
    max_hold_bars: int | None = 20
    min_rr: float = 1.5
    limit_cross_ticks: int = 0
    tick_size: float | None = None

    def __post_init__(self):
        if self.side not in ("long", "short"):
            raise ValueError("Invalid side")
        if self.entry_type not in ("next_open", "breakout", "limit"):
            raise ValueError("Invalid entry type")
        if self.signal_index < 0 or self.expiry_bars < 1 or (self.max_hold_bars is not None and self.max_hold_bars < 1):
            raise ValueError("Invalid signal or bar count")
        if not all(isfinite(x) and x > 0 for x in (self.stop, self.target)):
            raise ValueError("Stop and target must be valid positive prices")
        if (self.side == "long" and self.stop >= self.target) or (self.side == "short" and self.stop <= self.target):
            raise ValueError("Stop/target do not match direction")
        if self.entry_type != "next_open" and self.entry_price is None:
            raise ValueError("Pending orders need a trigger")
        if self.entry_price is not None and (not isfinite(self.entry_price) or self.entry_price <= 0):
            raise ValueError("Invalid intended entry")
        if not isfinite(self.min_rr) or self.min_rr < 0:
            raise ValueError("Invalid minimum RR")
        if self.limit_cross_ticks < 0 or (self.limit_cross_ticks and (self.tick_size is None or self.tick_size <= 0)):
            raise ValueError("Crossing fill requires positive tick_size")


@dataclass(frozen=True)
class MarketRules:
    is_etf: bool = False
    verified: bool = False
    adjustment_verified: bool = False
    availability_verified: bool = False
    t_plus_one: bool = False


@dataclass(frozen=True)
class ExecutionResult:
    status: str
    reason: str
    entry_index: int | None = None
    exit_index: int | None = None
    entry_price: float | None = None
    exit_price: float | None = None
    planned_rr: float | None = None
    net_rr: float | None = None
    gross_pnl: float | None = None
    round_trip_cost: float | None = None
    net_pnl: float | None = None
    initial_risk: float | None = None
    result_r: float | None = None
    flags: tuple[str, ...] = field(default_factory=tuple)


def net_rr(entry: float, stop: float, target: float, costs: CostModel) -> float:
    """RR on actual entry price, including assumed cost and stop slippage."""
    if not (min(stop, target) < entry < max(stop, target)):
        return -1.0
    cost = costs.round_trip(entry)
    return (abs(target - entry) - cost) / (abs(entry - stop) + cost + costs.slippage)


def _date_of(index, row):
    trade_date = row.get("trade_date", index)
    if hasattr(trade_date, "date"):
        return trade_date.date()
    if isinstance(trade_date, date):
        return trade_date
    if isinstance(trade_date, str):
        try:
            return date.fromisoformat(trade_date[:10])
        except ValueError:
            return None
    return None


def simulate_order(bars, plan: OrderPlan, costs: CostModel,
                   rules: MarketRules | None = None,
                   path: Literal["conservative", "optimistic"] = "conservative") -> ExecutionResult:
    """Simulate one plan until exit, cancellation or data end. No trading API."""
    if path not in {"conservative", "optimistic"}:
        raise ValueError("Invalid path")
    rules = rules or MarketRules()
    flags: list[str] = []
    entry_i = entry = rr = None
    intended_rr = None
    pending_exit = None
    entry_day = None
    d = 1 if plan.side == "long" else -1
    is_etf = rules.is_etf or costs.asset_class == "etf"

    def flag(value: str):
        if value not in flags:
            flags.append(value)

    def finish(status: str, reason: str, exit_i: int | None = None,
               exit_price: float | None = None) -> ExecutionResult:
        result = dict(status=status, reason=reason, entry_index=entry_i, entry_price=entry,
                      exit_index=exit_i, exit_price=exit_price, planned_rr=intended_rr, net_rr=rr,
                      flags=tuple(flags))
        if entry is not None and exit_price is not None:
            fee = costs.round_trip(entry)
            gross = d * (exit_price - entry)
            risk = abs(entry - plan.stop) + fee + costs.slippage
            result.update(gross_pnl=gross, round_trip_cost=fee, net_pnl=gross-fee,
                          initial_risk=risk, result_r=(gross-fee)/risk)
        return ExecutionResult(**result)

    if is_etf:
        if plan.side != "long":
            return finish("BLOCKED", "ETF_LONG_ONLY")
        if not (rules.verified and rules.adjustment_verified and rules.availability_verified):
            return finish("BLOCKED", "ETF_MARKET_RULES_OR_EXECUTION_PRICE_UNVERIFIED")
        if not {"entry_allowed", "exit_allowed"}.issubset(bars.columns):
            return finish("BLOCKED", "ETF_HALT_OR_LIMIT_AVAILABILITY_UNKNOWN")
        if costs.symbol == "513100":
            flag("CROSS_BORDER_ETF_VALUATION_RISK_UNVERIFIED")
    if not {"open", "high", "low", "close"}.issubset(bars.columns):
        return finish("BLOCKED", "MISSING_OHLC_FIELDS")
    if plan.signal_index >= len(bars):
        return finish("BLOCKED", "SIGNAL_INDEX_OUTSIDE_DATA")
    if not bars.index.is_monotonic_increasing or not bars.index.is_unique:
        return finish("BLOCKED", "NON_CHRONOLOGICAL_OR_DUPLICATE_BARS")

    def allowed(value) -> bool:
        # pandas iloc may upcast a mixed numeric row's integer flags to
        # floating-point 1.0. Accept only an explicit true/one; NaN, NA,
        # other numbers, and unrecognized strings are not verified.
        if isinstance(value, str):
            return value in ("True", "1")
        if isinstance(value, (bool, np.bool_)):
            return bool(value)
        return isinstance(value, Real) and isfinite(value) and value == 1

    def complete(row) -> bool:
        return allowed(row.get("is_closed", True))

    def parse(row):
        try:
            o,h,l,c = (float(row[k]) for k in ("open","high","low","close"))
        except (ValueError, TypeError):
            return None
        if not all(isfinite(x) and x > 0 for x in (o,h,l,c)) or h < max(o,c,l) or l > min(o,c,h):
            return None
        return o,h,l,c

    signal_row = bars.iloc[plan.signal_index]
    if not complete(signal_row) or parse(signal_row) is None:
        return finish("BLOCKED", "SIGNAL_BAR_NOT_VALID_COMPLETE")

    if plan.entry_price is not None:
        # Input intended price is the unslipped trigger or planning quote.
        candidate = plan.entry_price + (0 if plan.entry_type == "limit" else d * costs.slippage)
        intended_rr = net_rr(candidate, plan.stop, plan.target, costs)
        if intended_rr < plan.min_rr:
            return finish("CANCELLED_RR", "PLANNED_NET_RR_BELOW_THRESHOLD")

    def adverse(price):
        return price - d * costs.slippage

    def hit_target(h,l):
        return h >= plan.target if d == 1 else l <= plan.target

    def hit_stop(h,l):
        return l <= plan.stop if d == 1 else h >= plan.stop

    for i in range(plan.signal_index + 1, len(bars)):
        row = bars.iloc[i]
        values = parse(row)
        if not complete(row):
            return finish("OPEN" if entry is not None else "PENDING", "INCOMPLETE_BAR_SKIPPED")
        if values is None:
            return finish("BLOCKED", "INVALID_BAR_DURING_SIMULATION")
        o,h,l,c = values
        day = _date_of(bars.index[i], row) if is_etf and rules.t_plus_one else None
        if is_etf and rules.t_plus_one and day is None:
            return finish("BLOCKED", "ETF_TRADING_DATE_UNKNOWN")
        enter_ok = allowed(row.get("entry_allowed", True))
        exit_ok = allowed(row.get("exit_allowed", True))
        entered_here = False
        intrabar_entry = False
        is_target_hit, is_stop_hit = hit_target(h,l), hit_stop(h,l)

        if entry is None:
            # Open at or beyond target precedes any possible execution.
            if d * (o - plan.target) >= 0:
                return finish("MISSED", "TARGET_TOUCHED_BEFORE_ENTRY")
            if i > plan.signal_index + (1 if plan.entry_type == "next_open" else plan.expiry_bars):
                return finish("EXPIRED", "ENTRY_WINDOW_EXPIRED")
            fill = None
            if enter_ok:
                if plan.entry_type == "next_open":
                    fill = o + d * costs.slippage
                elif plan.entry_type == "breakout":
                    trigger = plan.entry_price
                    if d * (o-trigger) >= 0:
                        fill = o + d * costs.slippage
                    elif (h >= trigger if d == 1 else l <= trigger):
                        fill = trigger + d * costs.slippage
                        intrabar_entry = True
                else:
                    trigger = plan.entry_price
                    threshold = trigger - d * plan.limit_cross_ticks * (plan.tick_size or 0)
                    if d * (o-threshold) <= 0:
                        fill = o  # better actual opening quote, never worse than limit
                    elif (l <= threshold if d == 1 else h >= threshold):
                        fill = trigger
                        intrabar_entry = True
            if fill is None:
                if is_target_hit:
                    return finish("MISSED", "TARGET_TOUCHED_BEFORE_ENTRY")
                if i == plan.signal_index + (1 if plan.entry_type == "next_open" else plan.expiry_bars):
                    return finish("EXPIRED", "ENTRY_WINDOW_EXPIRED")
                continue
            if not (d * (fill-plan.stop) > 0 and d * (plan.target-fill) > 0):
                return finish("MISSED" if d*(fill-plan.target) >= 0 else "CANCELLED_INVALID_ENTRY",
                              "FILL_OUTSIDE_STOP_TARGET")
            if plan.entry_type == "limit" and intrabar_entry and is_target_hit:
                flag("PATH_UNKNOWN")
                if path == "conservative" and not is_stop_hit:
                    return finish("MISSED", "POSSIBLE_PRE_ENTRY_TARGET")
            rr = net_rr(fill, plan.stop, plan.target, costs)
            if rr < plan.min_rr:
                return finish("CANCELLED_RR", "ACTUAL_NET_RR_BELOW_THRESHOLD")
            entry_i, entry, entry_day = i, fill, day
            entered_here = True
            if costs.symbol:
                flag("ASSUMED_COSTS")

        can_exit = exit_ok and not (is_etf and rules.t_plus_one and day == entry_day)
        # A prior-prohibited stop, or elapsed holding timer, schedules market exit.
        if not entered_here:
            if pending_exit or (plan.max_hold_bars is not None and i-entry_i >= plan.max_hold_bars):
                reason = pending_exit or "TIME_EXIT"
                if can_exit:
                    return finish("FILLED", reason, i, adverse(o))
                pending_exit = reason
                flag("EXIT_DEFERRED")
            if d*(o-plan.stop) <= 0:
                if can_exit:
                    return finish("FILLED", "STOP_GAP", i, adverse(o))
                pending_exit = "STOP_DEFERRED"
                flag("EXIT_DEFERRED")
            if d*(o-plan.target) >= 0:
                if can_exit:
                    return finish("FILLED", "TARGET_GAP", i, plan.target)
                flag("TARGET_EXIT_PROHIBITED")

        if not can_exit:
            if is_stop_hit:
                pending_exit = "STOP_DEFERRED"
                flag("EXIT_DEFERRED")
            if is_target_hit:
                flag("TARGET_EXIT_PROHIBITED")
            continue

        # Entry at open establishes full intrabar window, while intrabar
        # breakout means a stop beyond trigger may have preceded the entry.
        if is_stop_hit and is_target_hit:
            flag("PATH_UNKNOWN")
            if path == "conservative":
                return finish("FILLED", "STOP_PATH_UNKNOWN", i, adverse(plan.stop))
            return finish("FILLED", "TARGET_PATH_UNKNOWN", i, plan.target)
        if is_stop_hit:
            if entered_here and intrabar_entry and plan.entry_type == "breakout":
                flag("PATH_UNKNOWN")
                if path == "optimistic" and d*(c-plan.stop) > 0:
                    continue
                return finish("FILLED", "STOP_PATH_UNKNOWN", i, adverse(plan.stop))
            return finish("FILLED", "STOP", i, adverse(plan.stop))
        if is_target_hit:
            return finish("FILLED", "TARGET", i, plan.target)
    return finish("OPEN" if entry is not None else "PENDING", "END_OF_AVAILABLE_DATA")
