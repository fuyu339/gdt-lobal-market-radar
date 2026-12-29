"""Production v4.2 老耿 G1/G2/G3/G4 rules (not v4.2-V research).

Single *historically frozen execution-time* zone version replay. An upstream
snapshot/archive supplies zone/obstacle evidence available at that time, not
a modern snapshot projected backwards. External evidence is tri-state;
UNKNOWN cannot enter a formal list. No orders or live trading.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from numbers import Integral, Real
from typing import Literal
import pandas as pd
from src.indicators import compute_indicators
from src.production.decisions.score import score_receipt,cost_basis_payload,horizontal_obstacle_stars,typed_obstacle_bounds,typed_obstacle_id

Truth = bool | None


def and3(*values: Truth) -> Truth:
    if any(v is False for v in values):
        return False
    if any(v is not True for v in values):
        return None
    return True


def _positive(x):
    try:
        return isfinite(float(x)) and float(x) > 0
    except (ValueError, TypeError):
        return False


def _finite_nonnegative(x):
    try:
        return isfinite(float(x)) and float(x) >= 0
    except (ValueError, TypeError):
        return False


@dataclass(frozen=True)
class FrozenZone:
    zone_id: str
    lower: float
    upper: float
    role: Literal["support", "resistance"]
    stars: float | None
    frozen_idx: int                # execution bar position of pre-event close
    period: str                   # own zone timeframe
    linked_mw_stars: float | None = None
    valid: Truth = None
    version: str | int = 1

    @classmethod
    def from_structure(cls, zone, execution_bars, *, frozen_idx: int, valid: Truth = None):
        """Adapt structure snapshot using EXPLICIT execution freeze index.

        Caller must verify snapshot existed at this bar's close and linkage
        is historical. Own-timeframe created_idx is never reused as exec idx.
        """
        if not 0 <= frozen_idx < len(execution_bars):
            raise ValueError("Invalid execution freeze position")
        stars = getattr(zone, "zone_stars", None)
        period = getattr(zone, "timeframe", None)
        linked = getattr(zone, "parent_stars", None)
        if period in {"MN","W1"} and stars is not None and stars >= 3.5:
            linked = stars
        elif getattr(zone,"associated_mn_w1",False) is not True:
            linked = None
        return cls(str(zone.zone_id), float(zone.zone_lower), float(zone.zone_upper),
                   zone.kind, stars, frozen_idx, period, linked,
                   and3(valid, True if zone.active else False), zone.zone_version)

    @property
    def formal_stars(self):
        # Linked monthly/weekly quality supplies execution-zone position score.
        return self.stars if self.period in {"MN","W1"} and self.stars is not None and self.stars>=3.5 else self.linked_mw_stars


@dataclass(frozen=True)
class Obstacle:
    obstacle_id: str
    lower: float
    upper: float
    role: Literal["support","resistance","both"]
    stars: float | None = None
    kind: Literal["horizontal","density","trendline","channel","gap","role_conversion"] = "horizontal"
    valid: Truth = None
    available_idx: int | None = None     # first bar-close when usable
    evidence_verified: Truth = None      # includes not-repaid gap/valid conversion


@dataclass(frozen=True)
class QuoteEvidence:
    reference_price: float | None = None
    reference_idx: int | None = None
    current_price: float | None = None
    current_idx: int | None = None
    c_win: float | None = None
    c_loss: float | None = None
    quote_verified: Truth = None
    costs_verified: Truth = None
    reference_is_first: Truth = None
    reference_at_open: Truth = None
    quote_source: str | None = None
    cost_source: str | None = None
    rr_gt8_reviewed: Truth = None
    cost_basis: object | None = None
    # Optional validated source quote suffix, never a fill or new eligibility.
    live_quote_path: object | None = None
    live_reference_at: object | None = None
    live_current_at: object | None = None
    live_current_bid: float | None = None
    live_current_ask: float | None = None
    live_confirmation_known_at: object | None = None
    live_cutoff: object | None = None
    # Only the typed adapter reconstructs the whole independently admitted
    # archive; completed-bar conflicts cannot retain an eligible reference.
    typed_full_quote_path: object | None = None


@dataclass(frozen=True)
class CommonEvidence:
    quality: str | None = None
    necessary_checks: tuple[Truth, ...] | None = None
    direction_allowed: Truth = None
    protection_reasonable: Truth = None
    liquidity_valuation_ok: Truth = None
    path_conflict_free: Truth = None


@dataclass
class GEvent:
    path: str
    direction: str
    status: str = "WATCH"
    event_id: str | None = None
    instrument: str = ""
    timeframe: str = ""
    zone_id: str = ""
    zone_version: str | int = 1
    zone_lower: float | None = None
    zone_upper: float | None = None
    zone_stars: float | None = None
    signal_idx: int | None = None
    signal_time: str | None = None
    p_idx: int | None = None
    p_body: float | None = None
    p_body_mean: float | None = None
    midpoint: float | None = None
    breakout_idx: int | None = None
    confirmation_idx: int | None = None
    confirmation_time: str | None = None
    confirmation_boundary: float | None = None
    confirmation_price: float | None = None     # actual first tradable quote only
    stop: float | None = None
    target: float | None = None
    target_obstacle: str | None = None
    pre_stop: float | None = None
    rr_current: float | None = None
    rr_plan: float | None = None
    rr_best: float | None = None
    rr_standard: float | None = None # PA-only K5; always N/A for G
    rr_net: float | None = None
    reaction_atr: float | None = None
    adx_pass: Truth = None
    score: int | None = None
    score_breakdown: dict = field(default_factory=dict)
    score_receipt: dict = field(default_factory=dict)
    target_geometry: dict = field(default_factory=dict)
    execution_costs: dict = field(default_factory=dict)
    g_pass: Truth = None
    common_pass: Truth = None
    eligible: Truth = None
    grade: str = "U"
    gates: dict[str, Truth] = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    retest_observations: list[dict] = field(default_factory=list)
    transitions: list[dict] = field(default_factory=list)
    last_status_idx: int | None = None
    evaluated_at: str | None = None
    reference_quote_index: int | None = None
    current_quote: float | None = None
    effective_entry: float | None = None
    quality_core: tuple[Truth,Truth,Truth] = (None,None,None)
    quality_confirmation_body: Truth = None
    quality_confirmation_distance: Truth = None

    def transition(self, status, idx=None, reason=""):
        self.status = status
        self.last_status_idx = idx
        self.transitions.append({"state": status,"idx": idx,"reason":reason})
        if reason:
            self.notes.append(reason)

    def flag(self, flag):
        if flag not in self.flags:
            self.flags.append(flag)


def adx_filter(adx, previous_adx, plus_di, minus_di, direction) -> Truth:
    """Chapter 27 exact threshold: rising ADX≥25 and strictly winning DI."""
    values = (adx, previous_adx, plus_di, minus_di)
    if not all(_finite_nonnegative(v) for v in values):
        return None
    if adx >= 25 and adx > previous_adx:
        if plus_di == minus_di:
            return False
        return bool(plus_di > minus_di if direction == "long" else minus_di > plus_di)
    return True


def buffers(instrument,timeframe,tick_size,atr_prior):
    """Chapter 28 buffers. δ and ATR must both be verified usable upstream."""
    if not _positive(tick_size) or not _positive(atr_prior):
        return None
    eu4 = instrument.upper().replace("/","") == "EURUSD" and timeframe == "H4"
    breakout = 0.0005 if eu4 else max(tick_size, .10*atr_prior)
    return breakout, breakout, max(tick_size,.05*atr_prior)


def _first_obstacle(obstacles, zone, direction, signal_idx, reference, atr, buffer, complete):
    """Audited empty != unchecked; never use an unproven farther target."""
    obstacles=tuple(obstacles)
    if any(not typed_obstacle_id(o.obstacle_id) for o in obstacles):
        return None,None,None,"OBSTACLE_IDENTITY_UNVERIFIED"
    if len({o.obstacle_id for o in obstacles})!=len(obstacles):
        return None,None,None,"DUPLICATE_OBSTACLE_ID"
    if not (_positive(reference) and _positive(atr) and _finite_nonnegative(buffer)):
        return None,None,None,"OBSTACLE_SEARCH_INPUT_INVALID"
    eligible, unverified_near = [], []
    role="resistance" if direction=="long" else "support"
    opposite="support" if direction=="long" else "resistance"
    valid_kinds={"horizontal","density","trendline","channel","gap","role_conversion"}
    for obs in obstacles:
        if obs.obstacle_id == zone.zone_id: continue
        valid_idx=isinstance(obs.available_idx,Integral) and not isinstance(obs.available_idx,bool) and obs.available_idx>=0
        if valid_idx and obs.available_idx > signal_idx:
            continue
        reviewed=obs.evidence_verified is True and valid_idx
        if obs.valid is False and reviewed: continue
        if obs.role==opposite and reviewed: continue
        if not typed_obstacle_bounds(obs.lower,obs.upper):
            complete=False;continue
        if direction == "long":
            if obs.upper < reference: continue
            dist = max(0,obs.lower-reference)
            target = obs.lower-buffer
        else:
            if obs.lower > reference: continue
            dist = max(0,reference-obs.upper)
            target = obs.upper+buffer
        if dist > 4*atr: continue
        if reviewed and obs.valid is True and obs.role in (role,"both"):
            stars=horizontal_obstacle_stars(obs.stars) if obs.kind=="horizontal" else None
            if obs.kind=="horizontal" and stars is not None and stars<3:
                continue
            proven=valid_idx and obs.kind in valid_kinds and (
                obs.kind!="horizontal" or stars is not None and stars>=3)
            if proven:
                eligible.append((dist,str(obs.obstacle_id),target));continue
        unverified_near.append((dist,str(obs.obstacle_id),target))
    if complete is not True:
        return None,None,None,"OBSTACLE_SET_INCOMPLETE"
    if not eligible:
        if unverified_near:return None,None,None,"NEARER_OBSTACLE_UNVERIFIED"
        return None,None,False,"AUDITED_NO_RELIABLE_OBSTACLE_WITHIN_4ATR"
    dist, oid, target = min(eligible)
    if any(x[0] <= dist for x in unverified_near):
        return None,None,None,"NEARER_OBSTACLE_UNVERIFIED"
    return target,oid,True,"FIRST_OBSTACLE_FROZEN"

def _touched(row,zone):
    return row.low <= zone.upper and row.high >= zone.lower


def _directional(row,d):
    return d*(row.close-row.open)>0


def _beyond(row, boundary,d):
    return d*(row.close-boundary)>0


def _target_hit(row,target,d):
    return target is not None and (row.high >= target if d == 1 else row.low <= target)


def _stop_hit(row,stop,d):
    return stop is not None and (row.low <= stop if d == 1 else row.high >= stop)


def _typed_ohlc_scalar(value):
    """A source price is a real numeric observation, not a coerced token."""
    try:return isinstance(value,Real) and not isinstance(value,bool) and isfinite(value) and value>0
    except (TypeError,ValueError,OverflowError):return False


def _valid_ohlc(bars):
    if not bars.index.is_unique or not bars.index.is_monotonic_increasing:
        return False
    cols = ["open","high","low","close"]
    if bars.columns.has_duplicates or any(c not in bars for c in cols):
        return False
    for i,(_, row) in enumerate(bars.iterrows()):
        if "is_closed" in bars and row["is_closed"] not in (True,1):
            return False
        # Read original column scalars; iterrows can coerce dtype.
        if not all(_typed_ohlc_scalar(bars[c].iat[i]) for c in cols):
            return False
        if row.high < max(row.open,row.close,row.low) or row.low > min(row.open,row.close,row.high):
            return False
    return True


def _grade(eligibility, score, status):
    if status in {"INVALID","EXPIRED","MISSED","COMPLETED","NOT_APPLICABLE"}:
        return "D"
    if eligibility is None:
        return "U"
    if eligibility is not True:
        return "C"
    return "A+" if score>=90 else "A" if score>=80 else "B" if score>=70 else "C"


def evaluate_g(event: GEvent, *, common=None, quote=None, environment=None, cutoff_idx=None):
    """Calculate independent hard gates and chapter 31 score, never override gates."""
    common=common or CommonEvidence()
    quote=quote or QuoteEvidence()
    assert event.path in {"G1","G2","G3","G4"}
    event.gates["data_quality"] = None if common.quality is None else common.quality in {"S","A","B"}
    checks=common.necessary_checks
    event.gates["five_necessary_checks"] = (None if checks is None or len(checks)!=5 else and3(*checks))
    symbol=event.instrument.upper().replace("/","").split(".")[0]
    domestic_etf=bool(symbol.isdigit() and len(symbol)==6)
    if symbol in {"DXY","US2Y","US10Y"} or domestic_etf and event.direction=="short":
        event.gates["direction_allowed"]=False
    else:
        event.gates["direction_allowed"] = common.direction_allowed
    event.gates["protection_reasonable"] = common.protection_reasonable
    event.gates["liquidity_valuation"] = common.liquidity_valuation_ok
    event.gates["path_order"] = False if "PATH_UNKNOWN" in event.flags else common.path_conflict_free
    event.gates["active"] = event.status not in {"INVALID","EXPIRED","COMPLETED","MISSED","NOT_APPLICABLE"}
    if event.status=="UNKNOWN":
        event.gates["active"]=None
    event.gates["adx"] = event.adx_pass
    age=None if event.confirmation_idx is None or cutoff_idx is None else max(0,cutoff_idx-event.confirmation_idx)
    common_keys=("data_quality","five_necessary_checks","zone","quote","protection_reasonable",
                 "target","rr","active","path_order","direction_allowed","liquidity_valuation",
                 "cost","price_order","history","rr_gt8","timeframe")
    event.common_pass=and3(*(event.gates.get(k) for k in common_keys))
    strategy_keys=("zone","trigger","confirm","adx","confirmation_boundary","active")
    strategy_hard=and3(*(event.gates.get(k) for k in strategy_keys))
    if event.status in {"NOT_APPLICABLE","INVALID","EXPIRED","MISSED","COMPLETED"}:
        strategy_hard=False
    rr_verified=and3(event.gates.get("quote"),event.gates.get("cost"),event.gates.get("price_order"))
    current_ready=and3(rr_verified,event.gates.get("confirmation_boundary"),event.gates.get("active"))
    state=event.status
    if current_ready is True:state="CURRENT"
    elif state not in {"INVALID","EXPIRED","COMPLETED","MISSED","NOT_APPLICABLE","UNKNOWN"}:
        state="WAIT_ENTRY" if event.confirmation_idx is not None else ("WAIT_CONFIRM" if event.path in {"G1","G2"} else "WAIT_RETEST") if event.signal_idx is not None else state
    touched=(event.signal_idx is not None if event.path in {"G1","G2"} else event.confirmation_idx is not None)
    if event.status=="UNKNOWN" and not touched:touched=None
    receipt=score_receipt("G",direction=event.direction,periods=environment,zone_stars=event.zone_stars,
        zone_touched=touched,reaction_atr=event.reaction_atr,
        signal_checks=(*event.quality_core,event.quality_confirmation_body,event.quality_confirmation_distance),
        rr_net=event.rr_net,rr_verified=rr_verified,rr_high_reviewed=quote.rr_gt8_reviewed,
        entry_state=state,confirmed_age_bars=age)
    event.score_receipt=receipt
    points=receipt["points"]
    # Preserve the five original numeric component fields. They are awarded
    # observation points until all pre-score hard evidence is established.
    event.score_breakdown={"environment":points["environment"],"zone_quality":points["zone_quality"],
                           "g_quality":points["signal_quality"],"net_rr":points["net_rr"],"execution":points["execution"]}
    event.score=receipt["score"]
    # Original §31 formal qualification is checked before scoring; a partial
    # numeric observation must never establish a known below-70 failure.
    freshness=None if age is None else 0<=age<6
    reaction_known=True if _finite_nonnegative(event.reaction_atr) else None
    score_ready=and3(strategy_hard,rr_verified,freshness,reaction_known,
                    *(event.gates.get(k) for k in ("target","rr","history","rr_gt8","timeframe")))
    event.gates["pre_score_strategy"]=strategy_hard
    event.gates["formal_score_ready"]=score_ready
    event.gates["score_70"]=event.score>=70 if score_ready is True else None
    if rr_verified is True:
        event.execution_costs={"c_win":quote.c_win,"c_loss":quote.c_loss,"cost_source":quote.cost_source,
                               "quote_source":quote.quote_source,"cost_basis":cost_basis_payload(quote.cost_basis)}
    else:event.execution_costs={}
    event.g_pass=and3(strategy_hard,event.gates["score_70"])
    event.eligible=and3(event.common_pass,event.g_pass)
    if event.eligible is True:
        event.transition("ELIGIBLE",cutoff_idx,"FORMAL_HARD_CONDITIONS_AND_SCORE_PASS")
    elif event.status=="ELIGIBLE":
        event.transition("WAIT_ENTRY",cutoff_idx,"FORMAL_EVIDENCE_NOT_ESTABLISHED")
    event.grade=_grade(event.eligible,event.score,event.status)
    return event


def reversal_trigger_components(bars, i, *, direction, lower, upper):
    """Original §25.1–3 technical G-R predicates; not proof of a first frozen touch.

    Input must be causal complete execution bars. Expose unknown rather than
    infer any prior valid zone, first-touch deadline, target, cost or fill.
    """
    out={"approach":None,"p_body":None,"s_candle":None,"trigger":None}
    if direction not in ("long","short") or not _positive(lower) or not _positive(upper) or lower>upper or not 11<=i<len(bars):return out
    # replay_g already validates the full frame; standalone use must validate
    # the exact P/S and ten-bar baseline window too.
    if not _valid_ohlc(bars.iloc[i-11:i+1]):return out
    d=1 if direction=="long" else -1;boundary=upper if d==1 else lower
    p=bars.iloc[i-1]; row=bars.iloc[i];history=bars.iloc[i-11:i-1]
    pbody=abs(p.close-p.open);pmean=float((history.close-history.open).abs().mean())
    a,b,c=(float(x) for x in bars.close.iloc[i-3:i])
    approach=bool(d*(b-a)<0 and d*(c-b)<0 and all(d*(x-boundary)>0 for x in (a,b,c)))
    p_valid=bool(d*(p.close-p.open)<0 and pbody>0 and pbody>=pmean)
    s_valid=bool(row.low<=upper and row.high>=lower and _directional(row,d) and _beyond(row,boundary,d))
    return {"approach":approach,"p_body":p_valid,"s_candle":s_valid,"trigger":bool(approach and p_valid and s_valid)}


def standard_retest_components(row, *, direction, lower, upper):
    """Original §26 standard, distinct from deep/shallow observations.

    Low-level legacy complete-bar mathematical fixtures may omit the flag;
    the actual G adapter independently requires is_closed on every input.
    An explicitly unclosed or invalid bar is unknown.
    """
    from src.patterns import valid_bar
    if direction not in ("long","short") or not _positive(lower) or not _positive(upper) or lower>upper or not valid_bar(row):
        return {"covered":None,"deep":None,"directional":None,"close_beyond":None,"standard":None}
    d=1 if direction=="long" else -1; boundary=upper if d==1 else lower
    covered=bool(row.low<=upper and row.high>=lower);deep=bool(row.low<lower if d==1 else row.high>upper)
    directional=bool(_directional(row,d));beyond=bool(_beyond(row,boundary,d))
    return {"covered":covered,"deep":deep,"directional":directional,"close_beyond":beyond,
            "standard":bool(covered and not deep and directional and beyond)}

def replay_g(bars, zone: FrozenZone, obstacles=(), *, instrument, timeframe, tick_size,
             quote=None, common=None, environment=None, obstacles_complete=False,
             history_complete=False, quality=None):
    """Replay at least 30 recent completed execution bars plus warmup upstream.

    Returns dict for each original G path. Do not supply revised/future zones;
    freeze_idx must refer to a close before the event; select actual archived
    snapshot. Replaying a single frozen zone doesn't replace daily archive
    persistence or production-wide exhaustive scans.
    """
    common=common or CommonEvidence(quality=quality)
    quote=quote or QuoteEvidence()
    obstacles=tuple(obstacles)
    stories={}
    validbars=False
    if isinstance(bars,pd.DataFrame):
        try:
            validbars=_valid_ohlc(bars)
        except (TypeError,ValueError,AttributeError):
            validbars=False
    indicators=compute_indicators(bars) if validbars and len(bars) else None
    last=len(bars)-1
    for path in ("G1","G2","G3","G4"):
        direction="long" if path in ("G1","G3") else "short"
        d=1 if direction=="long" else -1
        reversal=path in ("G1","G2")
        event=GEvent(path=path,direction=direction,instrument=instrument,timeframe=timeframe,
                     zone_id=zone.zone_id,zone_version=zone.version,zone_lower=zone.lower,
                     zone_upper=zone.upper,zone_stars=zone.formal_stars)
        stories[path]=event
        event.gates["history"]=True if history_complete else None
        # Known structure-only instruments and domestic ETF execution periods
        # are hard rules independent of optimistic external evidence.
        symbol=instrument.upper().replace("/","").split(".")[0]
        structure_only=symbol in {"DXY","US2Y","US10Y"}
        etf_symbol=bool(symbol.isdigit() and len(symbol)==6)
        event.gates["timeframe"]=not structure_only and (timeframe=="D1" or timeframe=="H4" and not etf_symbol)
        event.gates["zone"]=and3(zone.valid, None if zone.formal_stars is None else zone.formal_stars>=3.5)
        event.quality_core=(event.gates["zone"],None,None)
        relevant=(zone.role=="support" and path in ("G1","G4")) or (zone.role=="resistance" and path in ("G2","G3"))
        def done(status=None,idx=None,reason=""):
            if status:
                event.transition(status,idx,reason)
                if event.confirmation_idx is not None and idx==event.confirmation_idx+6 and validbars and idx<=last:
                    # §30.4/31.6 frozen 20261224.1: historical-only freshness
                    # for a processed sixth closed bar, including terminal.
                    event.transitions[-1]["history_freshness"]=1
            event.evaluated_at=str(bars.index[last]) if validbars and last>=0 else None
            evaluate_g(event,common=common,quote=quote,environment=environment,cutoff_idx=last)
        if not relevant:
            done("NOT_APPLICABLE",None,"ZONE_ROLE_NOT_APPLICABLE")
            continue
        if (not validbars or indicators is None or not 0<=zone.frozen_idx<=last or
            not _positive(zone.lower) or not _positive(zone.upper) or zone.lower>zone.upper or
            not _positive(tick_size)):
            done("UNKNOWN",None,"MISSING_VALID_COMPLETE_BARS_ZONE_OR_TICK")
            continue
        if event.gates["zone"] is False:
            done("INVALID",zone.frozen_idx,"FROZEN_ZONE_POSITION_HARD_CONDITION_FAILED")
            continue
        if event.gates["zone"] is None:
            event.flag("ZONE_EVIDENCE_UNVERIFIED")
        trigger_idx=None
        for i in range(zone.frozen_idx+1, min(last,zone.frozen_idx+12)+1 if reversal else last+1):
            row=bars.iloc[i]
            atr=indicators.atr20_prev.iloc[i]
            if reversal:
                if _touched(row,zone):
                    trigger_idx=i
                    break
            else:
                if not _positive(atr):
                    # No proof of breakpoint status in this historical interval.
                    event.flag("BREAKOUT_ATR_MISSING")
                    break
                brk,_,_=buffers(instrument,timeframe,tick_size,atr)
                boundary=zone.upper if d==1 else zone.lower
                if d*(row.close-boundary)>=brk:
                    trigger_idx=i
                    break
        if trigger_idx is None:
            if "BREAKOUT_ATR_MISSING" in event.flags:
                done("UNKNOWN",None,"BREAKOUT_DETECTION_INCOMPLETE")
            elif reversal and last-zone.frozen_idx>=12:
                done("EXPIRED",zone.frozen_idx+12,"FIRST_TOUCH_DEADLINE_12_BARS")
            else:
                done("WATCH",last,"AWAIT_FIRST_TOUCH_OR_CLOSED_BREAKOUT")
            continue
        i=trigger_idx
        row=bars.iloc[i]
        atr=float(indicators.atr20_prev.iloc[i])
        event.signal_idx=i
        event.signal_time=str(bars.index[i])
        event.event_id=f"{instrument}|{timeframe}|{zone.zone_id}|{path}|{direction}|{event.signal_time}"
        event.transition("TOUCH" if reversal else "BREAKOUT",i)
        if not _positive(atr):
            done("UNKNOWN",i,"SIGNAL_PREVIOUS_ATR20_MISSING")
            continue
        _, stop_buffer, target_buffer=buffers(instrument,timeframe,tick_size,atr)
        boundary=zone.upper if d==1 else zone.lower
        opposite=zone.lower if d==1 else zone.upper
        target, oid, gate, reason=_first_obstacle(obstacles,zone,direction,i,row.close,atr,target_buffer,obstacles_complete)
        event.target=target
        event.target_obstacle=oid
        if gate is True:
            selected=next((x for x in obstacles if x.obstacle_id==oid),None)
            if selected is not None:
                event.target_geometry={"obstacle_id":oid,"lower":selected.lower,"upper":selected.upper,
                    "kind":selected.kind,"role":selected.role,"stars":selected.stars,
                    "available_idx":selected.available_idx,"signal_idx":i,"target_buffer":target_buffer,
                    "search_origin":float(row.close),"search_origin_kind":"FROZEN_SIGNAL_CLOSE",
                    "atr20_before_signal":atr,"tick_size":float(tick_size)}
        event.gates["target"]=gate
        event.notes.append(reason)
        if reversal:
            if i<11:
                done("UNKNOWN",i,"P_BODY_10_BAR_AND_APPROACH_HISTORY_MISSING")
                continue
            p=bars.iloc[i-1]
            history=bars.iloc[i-11:i-1]
            pbody=abs(p.close-p.open)
            pmean=float((history.close-history.open).abs().mean())
            event.p_idx=i-1
            event.p_body=float(pbody)
            event.p_body_mean=pmean
            event.midpoint=float((p.open+p.close)/2)
            trigger_components=reversal_trigger_components(bars,i,direction=direction,lower=zone.lower,upper=zone.upper)
            event.gates.update(trigger_components)
            if event.gates["trigger"] is not True:
                event.quality_core=(event.gates["zone"],False,None)
                done("INVALID",i,"FIRST_TOUCH_FAILED_P_S_OR_STRICT_APPROACH")
                continue
            event.stop=float(min(zone.lower,row.low)-stop_buffer if d==1 else max(zone.upper,row.high)+stop_buffer)
            event.confirmation_boundary=float(max(boundary,event.midpoint) if d==1 else min(boundary,event.midpoint))
            event.transition("SIGNAL",i)
            event.transition("WAIT_CONFIRM",i,"HALF_BODY_REQUIRES_LATER_INDEPENDENT_CLOSE")
        else:
            event.breakout_idx=i
            event.gates["trigger"]=True
            event.pre_stop=float(zone.lower-stop_buffer if d==1 else zone.upper+stop_buffer)
            event.confirmation_boundary=boundary
            event.transition("WAIT_RETEST",i,"ONLY_STANDARD_RETEST_FORMAL")
        event.quality_core=(event.gates["zone"],True,None)
        if _target_hit(row,event.target,d):
            done("MISSED",i,"TARGET_TOUCHED_BEFORE_CONFIRMATION")
            continue
        # G-B predeclared invalidation is frozen at breakout. G-R stop fixed at S.
        limit=3 if reversal else 6
        confirm=None
        terminated=False
        for j in range(i+1,min(last,i+limit)+1):
            b=bars.iloc[j]
            active_stop=event.stop if reversal else event.pre_stop
            stop_hit=_stop_hit(b,active_stop,d)
            target_hit=_target_hit(b,event.target,d)
            if stop_hit and target_hit:
                event.flag("PATH_UNKNOWN")
            if stop_hit:
                done("INVALID",j,"PROTECTION_TOUCHED_DURING_CONFIRMATION_WAIT")
                terminated=True
                break
            if d*(b.close-opposite)<0:
                done("INVALID",j,"CLOSE_THROUGH_REVERSE_ZONE_BOUNDARY")
                terminated=True
                break
            if target_hit:
                done("MISSED",j,"TARGET_TOUCHED_BEFORE_CONFIRMATION")
                terminated=True
                break
            if reversal:
                if _beyond(b,event.confirmation_boundary,d):
                    confirm=j
                    break
            else:
                retest=standard_retest_components(b,direction=direction,lower=zone.lower,upper=zone.upper)
                covered=retest["covered"];deep=retest["deep"]
                if covered and deep and retest["close_beyond"]:
                    event.retest_observations.append({"idx":j,"type":"DEEP_EXPERIMENT_ONLY"})
                    continue
                if retest["standard"] is True:
                    confirm=j
                    event.retest_observations.append({"idx":j,"type":"STANDARD"})
                    ret_atr=indicators.atr20_prev.iloc[j]
                    ret_buffers=buffers(instrument,timeframe,tick_size,ret_atr)
                    if ret_buffers is None:
                        done("UNKNOWN",j,"RETEST_ATR_MISSING")
                        terminated=True
                        break
                    _, ret_stop_buffer,_=ret_buffers
                    # Chapter 30 freezes the original protection plan. Reuse
                    # the breakout-time buffer; retest-time ATR is validated,
                    # not used to widen the already-declared pre-stop.
                    candidate=float(min(zone.lower,b.low)-stop_buffer if d==1 else max(zone.upper,b.high)+stop_buffer)
                    # No retrospective expansion beyond the frozen invalidation boundary.
                    event.stop=max(candidate,event.pre_stop) if d==1 else min(candidate,event.pre_stop)
                    if event.stop!=candidate:
                        event.flag("STOP_WIDENING_PROHIBITED")
                        done("INVALID",j,"RETEST_PROPOSED_WIDER_THAN_PREDECLARED_STOP")
                        terminated=True
                    break
                if not covered:
                    distance=max(0,b.low-zone.upper) if d==1 else max(0,zone.lower-b.high)
                    b_atr=indicators.atr20_prev.iloc[j]
                    if _positive(b_atr) and distance<=.5*b_atr:
                        event.retest_observations.append({"idx":j,"type":"SHALLOW_EXPERIMENT_ONLY"})
                if j>=i+3 and i>=10:
                    seq=bars.iloc[j-2:j+1]
                    prior=bars.iloc[i-10:i]
                    if all(d*(x-boundary)>0 for x in seq.close) and float((seq.high-seq.low).mean())<=.7*float((prior.high-prior.low).mean()):
                        event.retest_observations.append({"idx":j,"type":"CONSOLIDATION_EXPERIMENT_ONLY"})
        if terminated:
            continue
        if confirm is None:
            if last>=i+limit:
                done("EXPIRED",i+limit,"HALF_BODY_CONFIRM_TIMEOUT" if reversal else "STANDARD_RETEST_TIMEOUT")
            else:
                done(None)
            continue
        event.confirmation_idx=confirm
        event.confirmation_time=str(bars.index[confirm])
        event.gates["confirm"]=True
        event.quality_core=(event.gates["zone"],True,True)
        cb=bars.iloc[confirm]
        hist=bars.iloc[max(0,confirm-10):confirm]
        if len(hist)==10:
            event.quality_confirmation_body=bool(abs(cb.close-cb.open)>=float((hist.close-hist.open).abs().median()) and _directional(cb,d))
        conf_atr=indicators.atr20_prev.iloc[confirm]
        if _positive(conf_atr):
            event.quality_confirmation_distance=bool(d*(cb.close-event.confirmation_boundary)>=.25*conf_atr)
        event.adx_pass=adx_filter(indicators.adx.iloc[confirm],indicators.adx.iloc[confirm-1],
                                  indicators.plus_di.iloc[confirm],indicators.minus_di.iloc[confirm],direction)
        event.transition("CONFIRMED",confirm)
        if event.adx_pass is False:
            # Chapter 25/26 cancels the formal G event. Preserve the observed
            # pattern as an observation, never a formal opportunity (C48-T16).
            event.flag("ADX_OBSERVATION_ONLY")
            done("INVALID",confirm,"ADX_DIRECTION_FILTER_DENIED_AT_CONFIRMATION")
            continue
        if event.adx_pass is None:
            event.flag("ADX_MISSING")
        # A verified first tradable quote gapped beyond target or protection
        # cannot represent a market fill at the old confirmation close.
        ref_verified=(quote.quote_verified is True and quote.reference_is_first is True and
                      bool(quote.quote_source) and quote.reference_idx is not None and
                      confirm<quote.reference_idx<=last+1 and _positive(quote.reference_price))
        ref_target=(ref_verified and event.target is not None and
                    d*(quote.reference_price-event.target)>=0)
        ref_stop=(ref_verified and event.stop is not None and
                  d*(quote.reference_price-event.stop)<=0)
        # A later quote must not rewrite a terminal earlier completed bar.
        # Evaluate the reference in its own bucket, not before historical bars.
        later_invalid=False
        for j in range(confirm+1,min(last,confirm+6)+1):
            b=bars.iloc[j]
            st=_stop_hit(b,event.stop,d)
            tg=_target_hit(b,event.target,d)
            same_ref=ref_verified and quote.reference_idx==j
            if (st and tg) or (same_ref and quote.reference_at_open is not True
                              and ((st and ref_target) or (tg and ref_stop))):
                event.flag("PATH_UNKNOWN")
                done("UNKNOWN",j,"POST_CONFIRM_STOP_AND_TARGET_ORDER_UNKNOWN")
                later_invalid=True
                break
            if same_ref and ref_target:
                done("MISSED",j,"FIRST_AVAILABLE_QUOTE_ALREADY_AT_TARGET")
                later_invalid=True
                break
            if same_ref and ref_stop:
                done("INVALID",j,"FIRST_AVAILABLE_QUOTE_THROUGH_PROTECTION")
                later_invalid=True
                break
            if st or d*(b.close-opposite)<0:
                done("INVALID",j,"POST_CONFIRM_PROTECTION_OR_ZONE_FAILED")
                later_invalid=True
                break
            if tg:
                before_ref=(quote.reference_idx is not None and j<quote.reference_idx)
                if quote.reference_idx==j and quote.reference_at_open is not True:
                    event.flag("PATH_UNKNOWN")
                    done("UNKNOWN",j,"TARGET_ENTRY_ORDER_UNKNOWN")
                else:
                    done("MISSED" if before_ref else "COMPLETED",j,"TARGET_REACHED")
                later_invalid=True
                break
        if later_invalid:
            continue
        if last-confirm>=6:
            # Existing G directional veto may invalidate on the final closed
            # bar (§27, §30.4), but a later bar's ADX may not revise it.
            final=confirm+6
            final_adx=adx_filter(indicators.adx.iloc[final],indicators.adx.iloc[final-1],
                                 indicators.plus_di.iloc[final],indicators.minus_di.iloc[final],direction)
            event.adx_pass=and3(event.adx_pass,final_adx)
            if event.adx_pass is False:
                event.flag("ADX_OBSERVATION_ONLY")
                done("INVALID",final,"CURRENT_ADX_DIRECTION_FILTER_DENIED")
            else:
                if event.adx_pass is None:event.flag("ADX_MISSING")
                done("EXPIRED",final,"POST_CONFIRM_SIX_BAR_TRACKING_EXPIRED")
            continue
        # Original §30.6: completion/protection in the still-open bar
        # cannot be lost by a later recovered quote. Never revise a completed
        # earlier terminal bar or invent a fill from two-sided geometry.
        if quote.typed_full_quote_path is not None and ref_verified:
            from src.production.lifecycle.live_quote_path import review_live_quote_path,VerifiedLiveQuotePath,_ts
            full=quote.typed_full_quote_path;known=_ts(quote.live_confirmation_known_at)
            confirmed=_ts(bars.index[confirm]);latest=_ts(bars.index[last])
            start=_ts(full.known_from) if isinstance(full,VerifiedLiveQuotePath) else None
            if None in (known,confirmed,latest,start) or start!=known or known<confirmed:
                conflict=("PATH_UNKNOWN","LIVE_QUOTE_PATH_IDENTITY_OR_CUTOFF_UNVERIFIED",None)
            else:
                conflict=review_live_quote_path(full,direction=direction,stop=event.stop,target=event.target,
                    source=quote.quote_source,ref_source=quote.quote_source,ref_at=quote.live_reference_at,
                    ref_price=quote.reference_price,current_at=quote.live_current_at,
                    current_bid=quote.live_current_bid,current_ask=quote.live_current_ask,last_completed=known,
                    known_not_before=known,cutoff=quote.live_cutoff)
            if conflict is not None and (conflict[2] is None or conflict[2]<=latest):
                # The completed-bar loop above preserved any already proved
                # terminal. A surviving path cannot ignore contradictory
                # earlier quotes or claim that any technical touch was a fill.
                event.flag("PATH_UNKNOWN")
                done("UNKNOWN",last+1,"TYPED_COMPLETED_QUOTE_HISTORY_CONFLICT")
                event.transitions[-1].update(observed_at=str(conflict[2]) if conflict[2] is not None else None,
                    boundary_status=conflict[0],boundary_reason=conflict[1],
                    quote_path_sha256=getattr(full,"evidence_sha256",None),
                    interpretation="TYPED_FULL_QUOTE_HISTORY_NOT_FILL")
                continue
            if conflict is None:event.flag("TYPED_FULL_QUOTE_HISTORY_VERIFIED_NO_BOUNDARY")
        if quote.live_quote_path is not None and ref_verified:
            from src.production.lifecycle.live_quote_path import review_live_quote_path,VerifiedLiveQuotePath,_ts
            known=_ts(quote.live_confirmation_known_at);confirm_close=_ts(bars.index[confirm]);latest=_ts(bars.index[last])
            tape=quote.live_quote_path
            start=_ts(tape.known_from) if isinstance(tape,VerifiedLiveQuotePath) else None
            actual_ref=_ts(quote.live_reference_at)
            if (None in (known,confirm_close,latest,start,actual_ref) or not confirm_close<=known<actual_ref
                    or start!=max(known,latest)
                    or (actual_ref>start and (not tape.rows or _ts(tape.rows[0][0])!=actual_ref))
                    or quote.current_price!=(quote.live_current_ask if d==1 else quote.live_current_bid)):
                terminal=("PATH_UNKNOWN","LIVE_QUOTE_PATH_IDENTITY_OR_CUTOFF_UNVERIFIED",None)
            else:
                terminal=review_live_quote_path(tape,direction=direction,stop=event.stop,target=event.target,
                    source=quote.quote_source,ref_source=quote.quote_source,ref_at=quote.live_reference_at,
                    ref_price=quote.reference_price,current_at=quote.live_current_at,
                    current_bid=quote.live_current_bid,current_ask=quote.live_current_ask,last_completed=bars.index[last],
                    known_not_before=known,cutoff=quote.live_cutoff)
            if terminal is not None:
                state,reason,observed=terminal
                if state=="PATH_UNKNOWN":event.flag("PATH_UNKNOWN");state="UNKNOWN"
                done(state,last+1,reason)
                event.transitions[-1].update(observed_at=str(observed) if observed is not None else None,
                    quote_path_sha256=tape.evidence_sha256 if isinstance(tape,VerifiedLiveQuotePath) else None,
                    interpretation="TECHNICAL_BOUNDARY_OBSERVATION_NOT_FILL")
                continue
            event.flag("LIVE_QUOTE_PATH_VERIFIED_NO_BOUNDARY")
        # A reference in the still-open bucket is later than every closed bar.
        if ref_verified and quote.reference_idx==last+1:
            if ref_target:
                done("MISSED",quote.reference_idx,"FIRST_AVAILABLE_QUOTE_ALREADY_AT_TARGET")
                continue
            if ref_stop:
                done("INVALID",quote.reference_idx,"FIRST_AVAILABLE_QUOTE_THROUGH_PROTECTION")
                continue
        # Recheck current ADX direction; a fresh veto also prohibits ranking.
        latest_adx=adx_filter(indicators.adx.iloc[last],indicators.adx.iloc[last-1],
                               indicators.plus_di.iloc[last],indicators.minus_di.iloc[last],direction)
        event.adx_pass=and3(event.adx_pass,latest_adx)
        if event.adx_pass is False:
            event.flag("ADX_OBSERVATION_ONLY")
            done("INVALID",last,"CURRENT_ADX_DIRECTION_FILTER_DENIED")
            continue
        if event.adx_pass is None:
            event.flag("ADX_MISSING")
        # Reaction measured from zone edge using only completed, post-touch bars.
        # G-B reaction begins at confirmed standard retest, not breakout excursion.
        rstart=i if reversal else confirm
        observed=bars.iloc[rstart:last+1]
        event.reaction_atr=max(0,float(observed.high.max()-boundary if d==1 else boundary-observed.low.min())/atr)
        # Quality point 5 requires no later reverse failure; lifecycle enforced above.
        # Current quote must prove first available execution AFTER confirmation.
        event.gates["quote"]=and3(quote.quote_verified,quote.reference_is_first,
            True if quote.quote_source else None,
            (None if not _positive(quote.reference_price) or not _positive(quote.current_price) or
             quote.reference_idx is None or quote.current_idx is None else
             bool(confirm<quote.reference_idx<=quote.current_idx and last<=quote.current_idx<=last+1)))
        event.gates["cost"]=and3(quote.costs_verified,True if quote.cost_source else None,
            True if _finite_nonnegative(quote.c_win) and _finite_nonnegative(quote.c_loss) else None)
        if event.gates["cost"] is not True:
            event.flag("NET_RR_ESTIMATE_OR_COST_UNVERIFIED")
        if event.gates["quote"] is not True:
            event.flag("QUOTE_REFERENCE_UNVERIFIED")
        if event.gates["quote"] is True and event.stop is not None and d*(quote.current_price-event.stop)<=0:
            done("INVALID",last,"CURRENT_VERIFIED_QUOTE_THROUGH_PROTECTION")
            continue
        if event.gates["quote"] is True and event.target is not None and d*(quote.current_price-event.target)>=0:
            done("COMPLETED",last,"CURRENT_VERIFIED_QUOTE_REACHED_TARGET")
            continue
        if _positive(quote.reference_price) and _positive(quote.current_price):
            event.confirmation_price=quote.reference_price
            event.current_quote=quote.current_price
            event.reference_quote_index=quote.reference_idx
            entry=max(quote.reference_price,quote.current_price) if d==1 else min(quote.reference_price,quote.current_price)
            event.effective_entry=entry
            # Use current quote, not the later-only favorable effective entry, to verify retention.
            actual_quote=event.gates["quote"] is True
            event.gates["confirmation_boundary"]=bool(d*(quote.current_price-event.confirmation_boundary)>0) if actual_quote else None
            if event.target is not None and event.stop is not None:
                # Original first verified quote is G's independent legal plan.
                # The conservative current quote does not rewrite historical RR_plan.
                if event.gates["quote"] is True and d*(quote.reference_price-event.stop)>0 and d*(event.target-quote.reference_price)>0:
                    event.rr_plan=abs(event.target-quote.reference_price)/abs(quote.reference_price-event.stop)
                    event.rr_best=event.rr_plan
                order_ok=bool(d*(entry-event.stop)>0 and d*(event.target-entry)>0)
                event.gates["price_order"]=order_ok if actual_quote else None
                if order_ok:
                    gain=abs(event.target-entry); risk=abs(entry-event.stop)
                    event.rr_current=gain/risk
                    if _finite_nonnegative(quote.c_win) and _finite_nonnegative(quote.c_loss):
                        event.rr_net=(gain-quote.c_win)/(risk+quote.c_loss)
                        event.gates["rr"]=bool(event.rr_net>=1.5) if actual_quote and event.gates["cost"] is True else None
                        event.gates["rr_gt8"]=quote.rr_gt8_reviewed if event.rr_net>8 else True
                    if event.gates.get("rr_gt8") is not True and event.rr_net is not None and event.rr_net>8:
                        event.flag("RR_GT8_REVIEW_REQUIRED")
                elif d*(entry-event.target)>=0 and event.gates["quote"] is True:
                    done("COMPLETED",last,"VERIFIED_CURRENT_QUOTE_REACHED_TARGET")
                    continue
                elif actual_quote:
                    done("INVALID",last,"PRICE_ORDER_OR_PROTECTION_INVALID")
                    continue
                else:
                    # Unverified numeric quote/cost estimates cannot settle a
                    # hard current boundary, terminal path, or RR failure.
                    event.flag("UNVERIFIED_QUOTE_PRICE_ORDER_UNRESOLVED")
        if event.gates.get("rr") is False:
            done("INVALID",last,"CURRENT_VERIFIED_NET_RR_LT_1_5")
            continue
        event.transition("WAIT_ENTRY",last,"CURRENT_QUOTE_AND_COST_GATES_PENDING_OR_READY")
        done(None)
    return stories
