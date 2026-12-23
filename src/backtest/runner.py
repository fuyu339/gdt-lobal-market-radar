"""Integrates independently generated frozen signals and causal executions.

For each experimental model and individual asset, permit one outstanding order
or position. The close of the bar at which an existing trade ends or a pending
order expires is eligible for a new signal. Never count an open trade as a
completed trade. Prefix-limited runs implement strict time-boundary censoring;
the scanner may see prior bars for indicator warmup, but no prior signal enters
a new segment. Conservative and optimistic OHLC paths are separate runs.
"""
from __future__ import annotations

from dataclasses import asdict
from collections import Counter, defaultdict
from math import isfinite
import pandas as pd
from src.statistics import trade_metrics

ORDER_PRIORITY={"PA0":0,"GR0":1,"GB0":2}
RAW_EXCLUDED={"NO_PATTERN","NO_PRIOR_ZONE_BREAKOUT","ATR_UNAVAILABLE",
              "INVALID_OR_INCOMPLETE_BAR","DATA_CONTINUITY_NOT_VERIFIED",
              "NO_PRIOR_TOUCHED_ZONE","WAITING_RETEST","NO_QUALIFYING_RETEST_YET"}

def temporal_splits(n:int, warmup_bars=250):
    """Index boundaries [start,end), chronological bar-count splits after warmup."""
    if n<=warmup_bars+4:
        raise ValueError("insufficient observations for three chronological splits after warmup")
    size=n-warmup_bars
    t=warmup_bars+int(size*.60)
    v=warmup_bars+int(size*.80)
    return {"TRAIN":(warmup_bars,t),"VALIDATION":(t,v),"OOS":(v,n)}

def _candidate_row(c):
    return c.to_dict() if hasattr(c,"to_dict") else asdict(c)

def _event_row(e):
    return e.to_dict() if hasattr(e,"to_dict") else asdict(e)

def _last_occupied(c,r,end):
    if r.status in ("OPEN","PENDING"):
        return end
    if r.exit_index is not None:
        return r.exit_index
    if r.status=="EXPIRED":
        return min(c.signal_idx+c.expiry_bars,end-1)
    # Cancellation might occur anywhere inside the submission window.
    # Without explicit cancellation timestamp, reserve its entire window.
    return min(c.signal_idx+c.expiry_bars,end-1)

def run_frame(frame, *, tick, costs, strategies=("PA0",), start=250, end=None,
              min_rr=1.5, path="conservative", rules=None, scanner=None, simulator=None,
              indicators=None, zone_history=None):
    """Run one chronological individual-asset/model segment, with audit rows.

    Data-frame should already have passed external quality checks. This public
    integration method also defensively validates index and OHLC/closed flags.
    No future row beyond end is passed to scanner or simulator. Caller-provided
    indicator/zone snapshots are only a testing hook, never loaded by CLI.
    """
    if scanner is None:
        from src.strategies import scan_signals as scanner
    if simulator is None:
        from src.execution import simulate_order as simulator
    from src.execution import OrderPlan
    end=len(frame) if end is None else end
    if not (1<=start<end<=len(frame)) or not isfinite(tick) or tick<=0:
        raise ValueError("invalid segment/tick size")
    f=frame.iloc[:end]
    if not f.index.is_monotonic_increasing or not f.index.is_unique:
        raise ValueError("duplicate or nonchronological bars")
    mandatory=["open","high","low","close"]
    if not set(mandatory).issubset(f.columns):
        raise ValueError("OHLC fields missing")
    for row in f[mandatory].itertuples(index=False,name=None):
        o,h,l,c=map(float,row)
        if not all(isfinite(v) and v>0 for v in (o,h,l,c)) or not (l<=min(o,c) and h>=max(o,c) and h>=l):
            raise ValueError("unvalidated OHLC row")
    if "is_closed" not in f or not f.is_closed.isin([True,1]).all():
        raise ValueError("explicit completed-bar data required")
    if costs.asset_class=="etf" and (rules is None or not (rules.verified and rules.adjustment_verified and rules.availability_verified)):
        return {"status":"BLOCKED","reason":"ETF rules, raw tradable scale or availability unverified",
                "signals":[],"events":[],"orders":[],"trades":[],"metrics":None,"filter_counts":[]}
    scan=scanner(f,tick,cost_win=costs.round_trip,
                 cost_loss=lambda entry: costs.round_trip(entry)+costs.slippage,
                 strategies=tuple(strategies),min_rr=min_rr, setup_start_idx=start,
                 indicators=None if indicators is None else indicators.iloc[:end],
                 zone_history=None if zone_history is None else zone_history[:end])
    events=[]
    for e in scan.events:
        if start<=e.bar_idx<end and e.strategy in strategies:
            events.append(_event_row(e))
    candidates=[c for c in scan.candidates if start<=c.signal_idx<end and c.strategy in strategies]
    by_bar=defaultdict(list)
    signals=[]
    for c in candidates:
        row=_candidate_row(c)
        if c.breakout_idx is not None and c.breakout_idx<start:
            row["portfolio_disposition"]="CROSS_BOUNDARY_SETUP_EXCLUDED"
        else:
            row["portfolio_disposition"]="UNSELECTED"
            by_bar[c.signal_idx].append((c,row))
        signals.append(row)
    occupied_until=-1
    orders=[]
    trades=[]
    for i,items in sorted(by_bar.items()):
        if i<occupied_until:
            for c,row in items:
                row["portfolio_disposition"]="ACTIVE_ORDER_OR_POSITION"
            continue
        if len({c.direction for c,row in items})>1:
            for c,row in items:
                row["portfolio_disposition"]="DIRECTION_CONFLICT"
            continue
        # Fixed model tie-break, solely pre-outcome facts.
        items=sorted(items,key=lambda item:(ORDER_PRIORITY[item[0].strategy],str(item[0].zone_id)))
        c,row=items[0]
        row["portfolio_disposition"]="ORDER_SUBMITTED"
        for _,other in items[1:]:
            other["portfolio_disposition"]="DUPLICATE_OR_OVERLAPPING_SIGNAL"
        plan=OrderPlan(side=c.direction, signal_index=c.signal_idx, entry_type=c.entry_type,
                       entry_price=c.intended_entry, stop=c.stop, target=c.target,
                       expiry_bars=c.expiry_bars,max_hold_bars=c.max_hold_bars,
                       min_rr=min_rr,tick_size=tick)
        r=simulator(f,plan,costs,rules=rules,path=path)
        order={**_candidate_row(c),**asdict(r),"order_time":str(f.index[i]),
               "entry_time":str(f.index[r.entry_index]) if r.entry_index is not None else None,
               "exit_time":str(f.index[r.exit_index]) if r.exit_index is not None else None,
               "stop_price":c.stop, "target_price":c.target,
               "total_cost":r.round_trip_cost,"exit_reason":r.reason,"path_assumption":path,
               "holding_bars":r.exit_index-r.entry_index+1 if r.exit_index is not None and r.entry_index is not None else None,
               "mae_r":None,"mfe_r":None}
        orders.append(order)
        occupied_until=max(occupied_until,_last_occupied(c,r,end))
        if r.status=="FILLED" and r.result_r is not None and r.exit_index is not None:
            trades.append(order.copy())
    # Different scanner phases emit different granularity; do not label all
    # event attempts as original signals. Report explicit observed counts and
    # unknown initial signal counts until a true one-event funnel is defined.
    count=Counter((e["strategy"],e["status"],e["reason"]) for e in events)
    filter_counts=[{"strategy":s,"event_status":st,"filter_id":reason,
                    "event_count":n,"input_count":None,"pass_count":None,
                    "reject_count":None,"unknown_count":None,
                    "pass_rate":None,"rejection_rate":None}
                   for (s,st,reason),n in sorted(count.items())]
    first=pd.Timestamp(f.index[start]); last=pd.Timestamp(f.index[-1])
    years=(last-first).total_seconds()/(365.2425*86400)
    filled=sum(o["entry_index"] is not None for o in orders)
    metrics=trade_metrics(trades,signals=None,
                          eligible=len(candidates),orders=len(orders),
                          filled=filled,observation_bars=end-start,years=years)
    metrics["order_status_counts"]=dict(Counter(o["status"] for o in orders))
    metrics["signal_disposition_counts"]=dict(Counter(s["portfolio_disposition"] for s in signals))
    metrics["scanner_event_count"]=len(events)
    metrics["signal_note"]="Qualified signals counted; scanner event frequencies are not a complete raw-signal funnel."
    metrics["intra_bar_ambiguity_flagged_count"]=sum("PATH_UNKNOWN" in o.get("flags",()) for o in orders)
    metrics["segment_open_or_pending_orders"]=sum(o["status"] in ("OPEN","PENDING") for o in orders)
    metrics["mae_mfe_note"]="Not implemented due to unknown intra-bar chronology."
    status="PARTIAL" if any(o["status"]=="BLOCKED" for o in orders) else "COMPLETED"
    return {"status":status,"reason":None,"signals":signals,"events":events,"orders":orders,
            "trades":trades,"metrics":metrics,"filter_counts":filter_counts,
            "segment":{"start":str(first),"end":str(last),"start_idx":start,"end_exclusive_idx":end}}
