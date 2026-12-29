"""Original v4.2 §29/44 conditional private EURUSD research execution.

This is an explicitly partial BID-OHLC proxy simulation. HistData M1 candles
carry BID prices only; no actual ASK or measured execution cost is available.
A full §29.8 estimated ROUND-TRIP cost is charged exactly once in quote units,
not embedded in a fabricated spread and charged again. It does NOT establish
actual RR, formal eligibility, verified obstacle universe, or tradable fills.
"""
from __future__ import annotations
from dataclasses import dataclass,asdict
from math import isfinite
from collections import Counter
import pandas as pd

EURUSD_PIP=.0001
@dataclass(frozen=True)
class HistoricalCost:
    name:str="SPEC_ESTIMATED_2_PIP"
    win_pips:float=2.0
    loss_pips:float=2.0
    source:str="v4.2-overall-spec-29.8"
    actual_cost_verified:bool=False
    quote_basis:str="OBSERVED_HISTDATA_BID_OHLC_PROXY"
    def __post_init__(self):
        if self.actual_cost_verified is not False or self.quote_basis!="OBSERVED_HISTDATA_BID_OHLC_PROXY":
            raise ValueError("This cost model supports only unverified historical BID proxy")
        if any(not isfinite(x) or x<0 for x in (self.win_pips,self.loss_pips)):
            raise ValueError("Round trip estimate must be nonnegative and finite")
    @property
    def win(self):return self.win_pips*EURUSD_PIP
    @property
    def loss(self):return self.loss_pips*EURUSD_PIP

def _price(x):
    try:y=float(x);return y if isfinite(y) and y>0 and not isinstance(x,bool) else None
    except (ValueError,TypeError):return None

def rr_estimate(entry,stop,target,direction,cost=HistoricalCost()):
    """Five-RR distinction: this function is an estimated current/plan proxy only."""
    e,s,t=map(_price,(entry,stop,target))
    if None in (e,s,t) or direction not in {"long","short"}:return None
    if not (s<e<t if direction=="long" else t<e<s):return None
    G=abs(t-e);D=abs(e-s)
    return {"rr_current_proxy_gross":G/D,"rr_net_estimated":(G-cost.win)/(D+cost.loss),
            "risk_quote_units_estimated":D+cost.loss,"reward_quote_units_estimated":G-cost.win,
            "cost_status":"ESTIMATED_ONLY","actual_rr_net":None,"formal_eligible":False}

def _get(candidate,key,default=None):
    return candidate.get(key,default) if isinstance(candidate,dict) else getattr(candidate,key,default)

def _row(bars,i):
    r=bars.iloc[i]
    try:
        vals=tuple(float(r[k]) for k in ("open","high","low","close"))
        o,h,l,c=vals
        if not all(isfinite(x) and x>0 for x in vals) or not l<=min(o,c)<=max(o,c)<=h or r.get("is_closed") not in (True,1):
            return None
        return vals
    except (KeyError,TypeError,ValueError):return None

def _bool(v):return v is True or v==1

def simulate_conditional_plan(frame,candidate,*,cost=HistoricalCost(),start=0,end=None,rr_min=1.5,
                              g_time_exit_bars=None,exit_variant="FIXED_PLUS_STRUCTURAL_CLOSE"):
    """One frozen candidate; chronological frame cutoff is exclusive.

    Candidate must identify a previously frozen zone, conditional nearest
    horizontal target and past signal/confirmation only. Caller must retain
    labels identifying missing full-zone, calendar and cost proofs. A pending
    or open trade crossing split/observed gap is censored; never cross-fill.
    The pessimistic path is the §30.5 research-only ambiguous-bar treatment.
    """
    if exit_variant not in {"FIXED_ONLY","FIXED_PLUS_STRUCTURAL_CLOSE"}:
        raise ValueError("Unknown exit research variant")
    if g_time_exit_bars not in (None,12):
        raise ValueError("Only separately labelled G 12-bar exit experiment supported")
    end=len(frame) if end is None else int(end)
    m=_get(candidate,"method");path=_get(candidate,"path")
    direction=_get(candidate,"direction")
    signal=_get(candidate,"signal_idx");confirm=_get(candidate,"confirmation_idx")
    freeze=_get(candidate,"freeze_idx");entry_type=_get(candidate,"entry_type")
    stop=_price(_get(candidate,"stop"));target=_price(_get(candidate,"target"));trigger=_price(_get(candidate,"intended_entry"))
    result={"event_id":_get(candidate,"event_id"),"method":m,"path":path,"direction":direction,
      "signal_idx":signal,"confirmation_idx":confirm,"entry_type":entry_type,
      "cost_profile":cost.name,"cost_status":"ESTIMATED_ONLY","actual_rr_net":None,"formal_eligible":False,
      "status":"BLOCKED","reason":None,"trigger_observed":False,"simulated_entry":False,
      "entry_index":None,"exit_index":None,"entry_time":None,"exit_time":None,
      "rr_net_estimated":None,"rr_current_proxy_gross":None,"result_r_estimated":None,"holding_bars":None,
      "path_assumption":"CONSERVATIVE_BID_PROXY","flags":[],"exit_variant":exit_variant,"structural_close_exit_verified":False,
      "g_time_exit_bars":g_time_exit_bars,"transitions":[]}
    def transition(state,index=None,reason=None):
        result["transitions"].append({"state":state,"bar_index":index,
            "observed_bar_end":str(frame.index[index]) if type(index) is int and 0<=index<len(frame) else None,
            "reason":reason})
    def end_result(status,reason):
        transition(status,result["exit_index"] if result["exit_index"] is not None else result.get("entry_index"),reason)
        return {**result,"status":status,"reason":reason}
    if _get(candidate,"formal_eligible") is not False or _get(candidate,"target_scope")!="HORIZONTAL_ONLY_UNVERIFIED":
        return end_result("BLOCKED","PRIVATE_CONDITIONAL_CANDIDATE_SCOPE_NOT_VERIFIED")
    if m not in {"PA","G"} or direction not in {"long","short"} or entry_type not in {"next_open","breakout","limit"}:
        return end_result("BLOCKED","CANDIDATE_METHOD_OR_ENTRY_PATH_MISSING")
    if not all(type(v) is int for v in (signal,confirm,freeze)) or not 0<=freeze<signal<=confirm<len(frame):
        return end_result("BLOCKED","FROZEN_ZONE_OR_CAUSAL_SIGNAL_UNVERIFIED")
    segment_start=_get(candidate,"segment_start_idx")
    segment_end=_get(candidate,"segment_end_idx")
    if type(segment_start) is not int or type(segment_end) is not int or not 0<=segment_start<=freeze<signal<=confirm<=segment_end<len(frame):
        return end_result("BLOCKED","CANDIDATE_SEGMENT_BOUNDS_UNVERIFIED")
    end=min(end,segment_end+1)
    if not 0<=start<end<=len(frame) or not start<=signal<=confirm<end:
        return end_result("EXCLUDED","SIGNAL_OR_CONFIRMATION_OUTSIDE_SEGMENT_SPLIT")
    if not frame.index.is_unique or not frame.index.is_monotonic_increasing or "continuity_break_before" not in frame:
        return end_result("BLOCKED","OBSERVED_SEGMENT_OR_CONTINUITY_MARKERS_MISSING")
    # Never carry a frozen observation across a recorded data gap/archive reset.
    if frame["continuity_break_before"].iloc[freeze+1:confirm+1].fillna(True).astype(bool).any():
        return end_result("BLOCKED","FROZEN_PLAN_CROSSES_OBSERVED_GAP")
    if None in (stop,target) or (direction=="long" and stop>=target) or (direction=="short" and stop<=target):
        return end_result("BLOCKED","PROVISIONAL_STOP_OR_TARGET_UNAVAILABLE_OR_INVALID")
    if entry_type!="next_open" and trigger is None:return end_result("BLOCKED","PENDING_ENTRY_PRICE_UNAVAILABLE")
    if g_time_exit_bars and m!="G":return end_result("BLOCKED","TIME_EXIT_12_IS_G_ONLY_EXPERIMENT")
    ttl=_get(candidate,"expiry_bars")
    if type(ttl) is not int or ttl<1:return end_result("BLOCKED","FROZEN_ENTRY_EXPIRY_REQUIRED")
    long=direction=="long";bias=1 if long else -1
    # Frozen role boundary from conditional candidate, never today's zone.
    invalidation=_price(_get(candidate,"invalidation_price"))
    if invalidation is None:
        invalidation=_price(_get(candidate,"zone_lower" if long else "zone_upper"))
    if exit_variant=="FIXED_PLUS_STRUCTURAL_CLOSE" and invalidation is None:
        return end_result("BLOCKED","STRUCTURAL_CLOSE_INVALIDATION_BOUNDARY_UNAVAILABLE")
    # Pre-entry after original signal/confirmation: next observed open is
    # a quote proxy; never use the signal candle's own extrema.
    transition("CONDITIONAL_SIGNAL_OBSERVED",signal,"PRIVATE_COMPONENT_ONLY")
    transition("CONFIRMATION_COMPONENT_OBSERVED",confirm,"FULL_FORMAL_OR_SCORE_NOT_VERIFIED")
    transition("WAIT_ENTRY",confirm,"STRICTLY_LATER_OBSERVED_BID_PROXY")
    entry_i=None;entry=None;risk=None;flags=result["flags"];pending_structure=False;pending_time=False
    limit_end=min(end,confirm+1+ttl)
    first=confirm+1
    if first>=end:return end_result("CENSORED_PENDING","SPLIT_OR_DATA_END_BEFORE_ENTRY")
    def at_stop(p):return p<=stop if long else p>=stop
    def at_target(p):return p>=target if long else p<=target
    for i in range(first,limit_end):
        if _bool(frame["continuity_break_before"].iloc[i]):return end_result("CENSORED_PENDING","OBSERVED_GAP_BEFORE_ENTRY")
        row=_row(frame,i)
        if row is None:return end_result("CENSORED_PENDING","OBSERVED_BAR_INVALID_BEFORE_ENTRY")
        o,h,l,c=row
        if at_target(o):return end_result("MISSED","TARGET_TOUCHED_AT_OPEN_BEFORE_ENTRY")
        if at_stop(o):return end_result("INVALID","STOP_BREACHED_AT_OPEN_BEFORE_ENTRY")
        if entry_type=="next_open":
            fired=True;open_fill=True;fill=o
        elif entry_type=="breakout":
            open_fill=o>=trigger if long else o<=trigger
            fired=open_fill or (h>=trigger if long else l<=trigger)
            fill=o if open_fill else trigger
        else:
            open_fill=o<=trigger if long else o>=trigger
            fired=open_fill or (l<=trigger if long else h>=trigger)
            fill=o if open_fill else trigger
        hit_t=at_target(h if long else l)
        hit_s=at_stop(l if long else h)
        if not fired:
            if hit_t:return end_result("MISSED","TARGET_TOUCHED_BEFORE_PENDING_TRIGGER")
            if hit_s:return end_result("INVALID","STOP_TOUCHED_BEFORE_PENDING_TRIGGER")
            continue
        result["trigger_observed"]=True
        transition("PENDING_TRIGGER_OBSERVED",i,"OBSERVED_BID_PROXY_NOT_EXECUTABLE_QUOTE")
        if not open_fill and entry_type=="limit" and hit_t:
            flags.append("PATH_UNKNOWN_TARGET_VS_LIMIT_ENTRY")
            return end_result("MISSED","CONSERVATIVE_TARGET_BEFORE_LIMIT_ENTRY")
        rr=rr_estimate(fill,stop,target,direction,cost)
        if rr is None:return end_result("INVALID","SIMULATED_ENTRY_OUTSIDE_STOP_TARGET")
        result.update(rr)
        transition("ESTIMATED_NET_RR_EVALUATED",i,cost.name)
        if rr["rr_net_estimated"]<rr_min:return end_result("RR_BELOW_ESTIMATED_MIN","ESTIMATED_NET_RR_BELOW_THRESHOLD_AT_PROXY_ENTRY")
        if rr["rr_net_estimated"]>8:return end_result("RR_REVIEW_REQUIRED","ESTIMATED_RR_ABOVE_8_NOT_INDEPENDENTLY_REVIEWED")
        entry_i=i;entry=fill;risk=rr["risk_quote_units_estimated"]
        result["simulated_entry"]=True;result["entry_index"]=i;result["entry_time"]=str(frame.index[i])
        transition("SIMULATED_ENTRY_BID_PROXY",i,"ESTIMATED_COST_ONLY")
        break
    if entry_i is None:
        return end_result("EXPIRED" if confirm+1+ttl<=end else "CENSORED_PENDING","PENDING_TRIGGER_NOT_OBSERVED")
    # Entries after signal and position exits through last available bar only.
    def close_trade(i,price,reason):
        # Cost charged once: target winner uses C_win, stop loss uses C_loss;
        # for structure/time exit select by gross signed P/L (conservative when zero).
        pnl=bias*(price-entry)
        fee=cost.win if reason.startswith("TARGET") or reason.startswith("FROZEN_TARGET") else cost.loss if reason.startswith("STOP") or reason.startswith("PROTECTIVE_STOP") else max(cost.win,cost.loss)
        net=pnl-fee
        result.update(exit_index=i,exit_time=str(frame.index[i]),holding_bars=i-entry_i+1,
                      result_r_estimated=net/risk,net_pnl_quote_units_estimated=net,
                      gross_pnl_quote_units_proxy=pnl,cost_quote_units_estimated=fee)
        return end_result("CLOSED_SIMULATED_ESTIMATE",reason)
    for i in range(entry_i,end):
        if i>entry_i and _bool(frame["continuity_break_before"].iloc[i]):
            return end_result("CENSORED_OPEN","OBSERVED_GAP_DURING_POSITION")
        row=_row(frame,i)
        if row is None:return end_result("CENSORED_OPEN","OBSERVED_BAR_INVALID_DURING_POSITION")
        o,h,l,c=row
        if i>entry_i:
            # Gap stop not held artificially at original level. Target gap
            # uses frozen target rather than favorable price improvement.
            if at_stop(o):return close_trade(i,o,"STOP_GAP_PROXY")
            if at_target(o):return close_trade(i,target,"TARGET_GAP_PROXY")
            if pending_structure:
                result["structural_close_exit_verified"]=True
                return close_trade(i,o,"STRUCTURE_CLOSE_INVALIDATION_NEXT_OPEN_PROXY")
            if pending_time:return close_trade(i,o,"G12_TIME_NEXT_OPEN_PROXY")
        hit_t=at_target(h if long else l);hit_s=at_stop(l if long else h)
        if hit_s:
            if hit_t:flags.append("PATH_UNKNOWN_STOP_VS_TARGET")
            if i==entry_i and entry_type!="next_open" and entry!=o:flags.append("PATH_UNKNOWN_ENTRY_VS_STOP")
            # §30.5 research only conservative stop-first.
            return close_trade(i,stop,"PROTECTIVE_STOP_PROXY")
        if hit_t:
            if i==entry_i and entry_type!="next_open" and entry!=o:flags.append("PATH_UNKNOWN_ENTRY_TARGET")
            return close_trade(i,target,"FROZEN_TARGET_PROXY")
        if exit_variant=="FIXED_PLUS_STRUCTURAL_CLOSE" and (c<invalidation if long else c>invalidation):
            pending_structure=True
            transition("STRUCTURE_CLOSE_INVALIDATION_WAIT_NEXT_OPEN",i,"FROZEN_CONDITIONAL_ZONE")
        if g_time_exit_bars and i-entry_i+1>=g_time_exit_bars:
            pending_time=True
            transition("G12_TIME_EXIT_WAIT_NEXT_OPEN",i,"SEPARATE_G_TIME_EXPERIMENT")
    return end_result("CENSORED_OPEN","SPLIT_OR_DATA_END_BEFORE_EXIT")

def summarize_attempts(attempts):
    rows=list(attempts);closed=[r for r in rows if r["status"]=="CLOSED_SIMULATED_ESTIMATE"]
    # Only completed simulated estimated returns. Censored positions excluded,
    # never awarded favorable endpoint mark-to-market.
    vals=[r["result_r_estimated"] for r in closed]
    wins=[x for x in vals if x>0];losses=[x for x in vals if x<0]
    cum=0.;peak=0.;dd=0.;run=0;longest=0
    for x in vals:
        cum+=x;peak=max(peak,cum);dd=max(dd,peak-cum)
        run=run+1 if x<0 else 0;longest=max(longest,run)
    n=len(rows);triggered=sum(r.get("trigger_observed") is True for r in rows)
    filled=sum(r.get("simulated_entry") is True for r in rows)
    return {"signal_candidates":n,"trigger_observed_count":triggered,"trigger_proxy_rate":triggered/n if n else None,
      "simulated_entry_count":filled,"simulated_entry_rate":filled/n if n else None,"closed_estimated_count":len(closed),
      "actual_fill_count":None,"win_rate_estimated":len(wins)/len(vals) if vals else None,
      "average_win_r_estimated":sum(wins)/len(wins) if wins else None,"average_loss_r_estimated":-sum(losses)/len(losses) if losses else None,
      "expectancy_r_estimated":sum(vals)/len(vals) if vals else None,
      "profit_factor_estimated":sum(wins)/-sum(losses) if losses else None,
      "max_realized_drawdown_r_estimated":dd if vals else None,"longest_consecutive_estimated_losses":longest if vals else None,
      "avg_holding_bars_estimated":sum(r["holding_bars"] for r in closed)/len(closed) if closed else None,
      "cumulative_r_estimated":sum(vals) if vals else None,"status_counts":dict(Counter(r["status"] for r in rows)),
      "formal_eligible":False,"actual_cost_verified":False,"partial_proxy_research_only":True}
