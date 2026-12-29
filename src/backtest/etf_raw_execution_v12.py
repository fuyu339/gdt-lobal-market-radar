"""Frozen V1.2 conditional long ETF OHLC execution; never broker fills.

All incoming OHLC and OrderPlan levels must be raw tradable prices. FX is
CNY per USD observed before each session. Cost debits are separate from raw
reference fills (including target limit); notional commission and effective
economic prices are explicit. No anonymous OHLC can prove a queue fill.
"""
from dataclasses import dataclass, field
from datetime import date
from math import isfinite, floor
from numpy import bool_
from src.execution import OrderPlan, _date_of

MULT = {"C0": 0., "C1": 1., "C2": 1.5, "C3": 2., "C4": 3.}

@dataclass(frozen=True)
class Dividend:
    ex_date: date
    record_date: date
    pay_date: date
    cash_per_share: float
    # Explicitly verified order-level adjustment instruction, not inferred
    # from a total-return series. None blocks held-order price handling.
    protection_ratio: float | None = None

@dataclass
class ETFResult:
    status: str
    reason: str
    scenario: str
    entry_index: int | None = None
    exit_index: int | None = None
    resolved_index: int | None = None
    entry_price: float | None = None
    exit_price: float | None = None
    planned_rr: float | None = None
    net_rr: float | None = None
    initial_risk: float | None = None
    result_r: float | None = None
    quantity: int = 0
    planned_quantity: int = 0
    gross_pnl: float | None = None
    round_trip_cost: float | None = None
    net_pnl: float | None = None
    dividend_usd: float | None = None
    flags: list = field(default_factory=lambda: ["CONDITIONAL_OHLC_MODEL", "NOT_ACTUAL_BROKER_EXECUTION"])
    ledger: list = field(default_factory=list)

def _date(value):
    return value if type(value) is date else date.fromisoformat(str(value)[:10])

def _cost(price, quantity, tick, m):
    return (max(price * quantity * .0005, 5.) * m,
            max(price * .0005, tick) * quantity * m)

def _economics(entry, stop, target, q, tick, m, fx):
    buy = sum(_cost(entry, q, tick, m))
    stop_cost = sum(_cost(stop, q, tick, m))
    target_cost = sum(_cost(target, q, tick, m))
    risk = ((entry-stop)*q + buy + stop_cost)/fx
    reward = ((target-entry)*q-buy-target_cost)/fx
    return risk, reward / risk if risk > 0 else -1., (entry*q+buy)/fx

def _availability(row, side, price):
    """True/False/None: eligible, proven unavailable, or queue unknown."""
    allowed = row.get(side + "_allowed")
    # numpy booleans accepted; None/NaN/other are not evidence.
    if not isinstance(allowed,(bool,bool_)):
        return None
    if not bool(allowed):
        return False
    boundary = row.get("limit_up" if side == "entry" else "limit_down")
    if boundary is None:
        # Verified no-limit flag supplied by caller, never inferred.
        return True if row.get("no_price_limit") is True else None
    try:
        boundary = float(boundary)
        if not isfinite(boundary) or boundary <= 0:
            return None
        at_limit = price >= boundary - 1e-9 if side == "entry" else price <= boundary + 1e-9
    except (TypeError, ValueError):
        return None
    if at_limit:
        return None
    return True

@dataclass(frozen=True)
class PreparedETFBars:
    # Created once from the already bounded private development frame.
    rows: tuple
    dates: tuple

def prepare_etf_bars(bars):
    from types import MappingProxyType
    rows=tuple((i,MappingProxyType(dict(row))) for i,row in
               (bars.iterrows() if hasattr(bars,"iterrows") else enumerate(bars)))
    ds=tuple(_date_of(i,row) for i,row in rows)
    if any(d is None for d in ds) or list(ds)!=sorted(set(ds)):
        raise ValueError("TRADE_DATES_INVALID")
    return PreparedETFBars(rows,ds)

def simulate_etf_order(bars, plan: OrderPlan, *, fx_asof, equity_usd,
                       cash_usd, scenario="C1", reserved_risk_usd=0.,
                       reserved_group_risk_usd=0., path="conservative",
                       corporate_actions=None, verified_market_rules=False,
                       fixed_risk_distance=None, fixed_reward_multiple=2.0,
                       t_plus_one=True):
    """One independent order; caller manages chronological portfolio/cash
    reservations and boundaries. Bars require trade_date, raw OHLC, explicit
    entry_allowed/exit_allowed, verified limit_up/down (or no_price_limit).
    Date keys either date or ISO string. FX must be known at session open.
    corporate_actions explicitly complete for supplied prefix; empty tuple
    is permitted only after caller verified no applicable actions.
    PnL, risk, costs returned in USD; prices/dividend/share in CNY.
    """
    if scenario not in MULT or path not in ("conservative", "optimistic", "censor"):
        raise ValueError("Unknown scenario/path")
    if not isinstance(t_plus_one,bool):
        raise ValueError("settlement rule must be explicit boolean")
    r = ETFResult("BLOCKED", "", scenario)
    decision_index = plan.signal_index
    def done(status, reason):
        r.status, r.reason, r.resolved_index = status, reason, decision_index
        return r
    if not verified_market_rules or corporate_actions is None:
        return done("BLOCKED", "MARKET_RULES_OR_ACTION_LEDGER_UNVERIFIED")
    if plan.side != "long" or plan.entry_type not in ("next_open", "breakout"):
        return done("BLOCKED", "UNSUPPORTED_ETF_PLAN")
    tick = plan.tick_size
    if tick is None or tick <= 0:
        return done("BLOCKED", "RAW_TICK_UNKNOWN")
    if any(not isfinite(float(x)) or x < 0 for x in (equity_usd, cash_usd, reserved_risk_usd, reserved_group_risk_usd)):
        return done("BLOCKED", "ACCOUNT_STATE_INVALID")
    if any(abs(p/tick-round(p/tick)) > 1e-6 for p in (plan.stop, plan.target) if p is not None):
        return done("BLOCKED", "RAW_PLAN_NOT_TICK_ALIGNED")
    if isinstance(bars,PreparedETFBars):
        rows,ds=bars.rows,bars.dates
        if len(rows)!=len(ds) or plan.signal_index>=len(rows):
            return done("BLOCKED", "TRADE_DATES_INVALID")
    else:
        try:
            prepared=prepare_etf_bars(bars)
        except ValueError:
            return done("BLOCKED", "TRADE_DATES_INVALID")
        rows,ds=prepared.rows,prepared.dates
        if plan.signal_index>=len(rows):
            return done("BLOCKED", "TRADE_DATES_INVALID")
    try:
        acts = sorted(corporate_actions, key=lambda a: _date(a.ex_date))
        by_ex = {_date(a.ex_date): a for a in acts}
        if len(by_ex) != len(acts) or any(not _date(a.record_date) <= _date(a.ex_date) <= _date(a.pay_date) or not isfinite(a.cash_per_share) or a.cash_per_share < 0 for a in acts):
            return done("BLOCKED", "CORPORATE_ACTION_INVALID")
    except (AttributeError, TypeError, ValueError):
        return done("BLOCKED", "CORPORATE_ACTION_INVALID")
    def fx(d):
        try:
            v = float(fx_asof.get(d, fx_asof.get(d.isoformat())))
            return v if isfinite(v) and v > 0 else None
        except (TypeError, ValueError, AttributeError):
            return None
    def prices(i):
        row = rows[i][1]
        closed = row.get("is_closed")
        if not isinstance(closed,(bool,bool_)) or not bool(closed):
            return None
        try:
            o,h,l,c = [float(row[k]) for k in ("open","high","low","close")]
            if not all(isfinite(v) and v > 0 and abs(v/tick-round(v/tick)) < 1e-5 for v in (o,h,l,c)) or l > min(o,c) or h < max(o,c):
                return None
            return o,h,l,c
        except (TypeError, ValueError, KeyError):
            return None
    s = plan.signal_index
    p = prices(s)
    sf = fx(ds[s])
    if p is None or sf is None:
        return done("BLOCKED", "SIGNAL_RAW_PRICE_OR_FX_UNKNOWN")
    intended = plan.entry_price if plan.entry_price is not None else p[3]
    stop,target = plan.stop,plan.target
    fixed_template = fixed_risk_distance is not None
    if fixed_template:
        # §49.2 precommitted distance, not a future-adjusted native plan.
        # At confirmation estimate relative to known close; at next open
        # re-anchor only the precommitted fixed distance/target multiple.
        if plan.entry_type != "next_open" or not isfinite(fixed_risk_distance) or fixed_risk_distance<=0 or not isfinite(fixed_reward_multiple) or fixed_reward_multiple<=0:
            return done("BLOCKED", "FIXED_CONTROL_TEMPLATE_INVALID")
        stop=floor((intended-fixed_risk_distance)/tick+1e-9)*tick
        target=floor((intended+fixed_reward_multiple*fixed_risk_distance)/tick+1e-9)*tick
        if stop<=0:
            return done("BLOCKED", "FIXED_CONTROL_STOP_INVALID")
        r.flags.append("PRECOMMITTED_FIXED_RISK_CONTROL")
    if not stop < intended < target:
        return done("CANCELLED_RR", "PLANNED_GEOMETRY_INVALID")
    if abs(intended/tick-round(intended/tick)) > 1e-6:
        return done("BLOCKED", "RAW_ENTRY_NOT_TICK_ALIGNED")
    budget = max(0., min(.005*equity_usd, .02*equity_usd-reserved_risk_usd, .01*equity_usd-reserved_group_risk_usd))
    m = MULT[scenario]
    # floor once using upper bound, then integer binary search including order
    # minimum fee; no upward resizing after actual fill.
    hi = max(0, min(floor(budget*sf/(intended-stop)/100), floor(cash_usd*sf/intended/100)))
    lo = 0
    while lo < hi:
        mid = (lo+hi+1)//2
        risk,rr,cash = _economics(intended,stop,target,mid*100,tick,m,sf)
        if risk <= budget+1e-9 and cash <= cash_usd+1e-9:
            lo = mid
        else:
            hi = mid-1
    q = lo*100
    r.planned_quantity = q
    if not q:
        return done("CANCELLED_RISK", "NO_LEGAL_LOT_WITHIN_RISK_CASH")
    _,r.planned_rr,_ = _economics(intended,stop,target,q,tick,m,sf)
    if r.planned_rr < plan.min_rr:
        return done("CANCELLED_RR", "PLANNED_NET_RR_BELOW_THRESHOLD")
    pending_exit = None
    dividends = []
    for i in range(s+1,len(rows)):
        decision_index = i
        row,d = rows[i][1],ds[i]
        if not (p := prices(i)):
            return done("BLOCKED", "RAW_BAR_MISSING_OR_INVALID")
        o,h,l,c = p
        if not r.quantity and plan.entry_type == "breakout" and i-s > plan.expiry_bars:
            return done("EXPIRED", "BREAKOUT_NOT_TRIGGERED")
        # Ex-date must not be evaluated against stale raw prices.
        if d in by_ex:
            if not r.quantity:
                return done("UNKNOWN", "PENDING_ORDER_CROSSES_EX_DATE")
            a = by_ex[d]
            ratio = a.protection_ratio
            if ratio is None or not isfinite(ratio) or ratio <= 0:
                return done("BLOCKED", "HELD_PROTECTION_MAPPING_UNVERIFIED")
            new_stop = floor(stop*ratio/tick+1e-9)*tick
            new_target = floor(target*ratio/tick+1e-9)*tick
            entitled = ds[r.entry_index] <= _date(a.record_date) < d
            if stop-new_stop > (a.cash_per_share if entitled else 0.) + 1e-9:
                return done("BLOCKED", "CORPORATE_ACTION_RISK_EXPANSION")
            stop,target = new_stop,new_target
            r.ledger.append(dict(kind="VERIFIED_PROTECTION_ADJUSTMENT", date=d.isoformat(), stop=stop, target=target))
            if not 0 < stop < target:
                return done("BLOCKED", "ADJUSTED_PROTECTION_INVALID")
        if not r.quantity:
            if not fixed_template and (o <= stop or o >= target):
                return done("MISSED", "OPEN_THROUGH_STOP_OR_TARGET_BEFORE_ENTRY")
            price = o if plan.entry_type == "next_open" or o >= intended else intended if h >= intended else None
            if fixed_template and price is not None:
                stop=floor((price-fixed_risk_distance)/tick+1e-9)*tick
                target=floor((price+fixed_reward_multiple*fixed_risk_distance)/tick+1e-9)*tick
                if not 0<stop<price<target:
                    return done("BLOCKED","FIXED_CONTROL_ACTUAL_GEOMETRY_INVALID")
            if price is None:
                if l <= stop or h >= target:
                    return done("MISSED", "INVALIDATED_BEFORE_TRIGGER")
                continue
            av = _availability(row, "entry", price)
            if av is None:
                return done("UNKNOWN", "ENTRY_AVAILABILITY_OR_LIMIT_QUEUE_UNKNOWN")
            if not av:
                continue
            intrabar = price != o
            if intrabar and h >= target:
                # Daily OHLC cannot establish first executable breakout
                # quote vs target already passed (including a discontinuous
                # price jump). No same-day T+1 target award or fabricated fill.
                r.flags.extend(["PATH_UNKNOWN","POSSIBLE_TARGET_BEFORE_ENTRY_OR_SAME_BAR_TARGET_ORDER" if not t_plus_one else "POSSIBLE_TARGET_BEFORE_ENTRY_OR_TPLUS1_HOLDING",path.upper()])
                return done("UNKNOWN","INTRABAR_ENTRY_TARGET_EXECUTION_ORDER_UNKNOWN")
            if intrabar and l <= stop:
                r.flags.append("PATH_UNKNOWN")
                if path == "censor":
                    return done("UNKNOWN", "INTRABAR_ENTRY_STOP_ORDER_UNKNOWN")
                # Low before trigger cancels vs post-trigger deferred stop:
                # default adverse assumes post-trigger. Optimistic permits
                # pre-entry stop touch instead of charging a deferred stop.
                if path == "optimistic":
                    r.flags.append("OPTIMISTIC_STOP_BEFORE_ENTRY_NOT_CHARGED")
            ef = fx(d)
            if ef is None:
                return done("BLOCKED", "ENTRY_FX_UNKNOWN")
            risk,rr,cash = _economics(price,stop,target,q,tick,m,ef)
            r.net_rr = rr
            if rr < plan.min_rr:
                return done("CANCELLED_RR", "ACTUAL_ENTRY_NET_RR_BELOW_THRESHOLD")
            if risk > budget+1e-9 or cash > cash_usd+1e-9:
                return done("CANCELLED_RISK", "ACTUAL_ENTRY_RISK_OR_CASH_EXCEEDED")
            r.quantity,r.entry_index,r.entry_price,r.initial_risk = q,i,price,risk
            comm,slip = _cost(price,q,tick,m)
            r.ledger.append(dict(kind="BUY",date=d.isoformat(),raw_price=price,economic_price=price+slip/q,quantity=q,fx=ef, commission_cny=comm,slippage_cny=slip))
            # T+1; stops after known opening entry or conservative uncertain
            # intrabar chronology are deferred; prohibited target never won.
            same_day_price,same_day_reason=None,None
            if t_plus_one:
                if l <= stop and not (intrabar and path == "optimistic"):
                    pending_exit = "DEFERRED_TPLUS1_STOP"
                    r.flags.append("TPLUS1_STOP_DEFERRED")
                if h >= target:
                    r.flags.append("TPLUS1_TARGET_NOT_EXECUTABLE")
            else:
                # T+0 open entry: both within-day exit orders require explicit
                # path; intrabar entry/target ambiguity is already censored.
                stop_reached=l<=stop and not (intrabar and path=="optimistic")
                target_reached=h>=target
                if stop_reached and target_reached:
                    r.flags.append("PATH_UNKNOWN")
                    if path=="censor":return done("UNKNOWN","STOP_TARGET_ORDER_UNKNOWN")
                    same_day_price,same_day_reason=(stop,"STOP") if path=="conservative" else (target,"TARGET_LIMIT")
                elif stop_reached:same_day_price,same_day_reason=stop,"STOP"
                elif target_reached:same_day_price,same_day_reason=target,"TARGET_LIMIT"
            if same_day_price is None:
                continue
            # Set fields below exactly as for a subsequent session exit.
            price,reason=same_day_price,same_day_reason
        else:
            price,reason = None,None
            if pending_exit or (plan.max_hold_bars is not None and i-r.entry_index >= plan.max_hold_bars):
                price,reason = o,pending_exit or "TIME_EXIT"
            elif o <= stop:
                price,reason = o,"STOP_GAP"
            elif o >= target:
                price,reason = target,"TARGET_LIMIT"
            elif l <= stop and h >= target:
                r.flags.append("PATH_UNKNOWN")
                if path == "censor":
                    return done("UNKNOWN", "STOP_TARGET_ORDER_UNKNOWN")
                price,reason = (stop,"STOP") if path == "conservative" else (target,"TARGET_LIMIT")
            elif l <= stop:
                price,reason = stop,"STOP"
            elif h >= target:
                price,reason = target,"TARGET_LIMIT"
        if price is not None:
            av = _availability(row,"exit",price)
            if av is None:
                return done("UNKNOWN","EXIT_AVAILABILITY_OR_LIMIT_QUEUE_UNKNOWN")
            if not av:
                if reason != "TARGET_LIMIT":
                    pending_exit = reason
                continue
            xf = fx(d)
            if xf is None:
                return done("BLOCKED","EXIT_FX_UNKNOWN")
            r.exit_index,r.exit_price = i,price
            comm,slip = _cost(price,q,tick,m)
            r.ledger.append(dict(kind="SELL",date=d.isoformat(),raw_price=price,economic_price=price-slip/q,quantity=q,fx=xf,commission_cny=comm,slippage_cny=slip))
            buy = r.ledger[0]
            # Entitlement held at record-date close, excludes sell-date
            # close. Confirm payment inside supplied permitted window.
            for a in acts:
                record,pay = _date(a.record_date),_date(a.pay_date)
                if ds[r.entry_index] <= record < d and a.cash_per_share:
                    if pay > ds[-1] or (pf := fx(pay)) is None:
                        return done("BLOCKED","DIVIDEND_PAYMENT_OR_FX_UNKNOWN")
                    amount = a.cash_per_share*q
                    dividends.append(amount/pf)
                    r.ledger.append(dict(kind="DIVIDEND_PAYMENT",date=pay.isoformat(),record_date=record.isoformat(),amount_cny=amount,fx=pf))
            r.dividend_usd = sum(dividends)
            r.gross_pnl = price*q/xf-buy["raw_price"]*q/buy["fx"]+r.dividend_usd
            r.round_trip_cost = (comm+slip)/xf+(buy["commission_cny"]+buy["slippage_cny"])/buy["fx"]
            r.net_pnl = r.gross_pnl-r.round_trip_cost
            r.result_r = r.net_pnl/r.initial_risk
            return done("FILLED",reason)
    return done("OPEN" if r.quantity else "PENDING","CENSORED_AT_DEVELOPMENT_BOUNDARY")

