"""Fail-closed runtime boundary for original v4.2 G paths.

Only accepts explicitly approved production snapshot bars, historical frozen
zones and signal-time obstacle sets, directional actual quotes, and auditable
cost/special-field evidence. Never reads v4.2-V research output, fabricates
evidence, submits trade orders or claims full-market enumeration.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from hashlib import sha256
from math import isfinite
from numbers import Real
import json
from typing import Literal
import pandas as pd
from src.production.g import (
    FrozenZone, Obstacle, QuoteEvidence, CommonEvidence, GEvent, replay_g, _typed_ohlc_scalar,
)
from src.production.decisions import AND
from src.production.decisions.score import make_execution_binding,score_input_sha256,typed_obstacle_bounds,typed_obstacle_id,obstacle_archive_sha256,selected_geometry_sha256


@dataclass(frozen=True)
class ApprovedGFrame:
    bars: pd.DataFrame
    snapshot_id: str
    instrument_id: str
    symbol: str
    timeframe: str
    source_id: str
    approved_as_of: str | datetime | pd.Timestamp
    approved: bool | None
    identity_verified: bool | None
    continuity_verified: bool | None
    timestamp_semantics_verified: bool | None
    freshness_verified: bool | None
    dataset: str = "v4.2-production"


@dataclass(frozen=True)
class GZoneArchive:
    zone: FrozenZone
    proof_id: str
    instrument_id: str
    timeframe: str
    as_of: str | datetime | pd.Timestamp
    max_input_bar_end: str | datetime | pd.Timestamp
    prefix_sha256: str
    provenance: Literal["archived", "causal_replay"]
    causality_verified: bool | None
    archived_at: str | datetime | pd.Timestamp | None = None
    dataset: str = "v4.2-production"
    clock: object | None = None


@dataclass(frozen=True)
class GObstacleArchive:
    obstacles: tuple[Obstacle, ...]
    proof_id: str
    instrument_id: str
    timeframe: str
    signal_index: int
    as_of: str | datetime | pd.Timestamp
    max_input_bar_end: str | datetime | pd.Timestamp
    prefix_sha256: str
    provenance: Literal["archived", "causal_replay"]
    causality_verified: bool | None
    complete: bool | None
    archived_at: str | datetime | pd.Timestamp | None = None
    dataset: str = "v4.2-production"
    clock: object | None = None


@dataclass(frozen=True)
class GQuoteArchive:
    quote: QuoteEvidence
    proof_id: str
    instrument_id: str
    timeframe: str
    side: Literal["ask", "bid"]
    reference_at: str | datetime | pd.Timestamp
    current_at: str | datetime | pd.Timestamp
    verified_at: str | datetime | pd.Timestamp
    cost_verified_at: str | datetime | pd.Timestamp
    cost_effective_at: str | datetime | pd.Timestamp
    cost_valid_through: str | datetime | pd.Timestamp
    # This is an explicit independent freshness determination: timestamp<=cutoff
    # alone does not establish that a quote is current by the market's calendar.
    freshness_verified: bool | None
    special_fields_verified: bool | None
    dataset: str = "v4.2-production"
    live_quote_path: object | None = None
    live_confirmation_known_at: object | None = None
    current_bid: float | None = None
    current_ask: float | None = None
    reference_bid: float | None = None
    reference_ask: float | None = None
    # Actual production must supply the independently admitted source archive,
    # timed cost and confirmation clock, not just an optional caller tape.
    quote_archive: object | None = None
    timed_cost: object | None = None
    confirmation_clock: object | None = None


@dataclass(frozen=True)
class GAdapterInput:
    frame: ApprovedGFrame | None
    zone: GZoneArchive | None
    obstacles: GObstacleArchive | None
    quote: GQuoteArchive | None
    common: CommonEvidence | None
    environment: dict[str, str] | None
    tick_size: float | None
    path: Literal["G1", "G2", "G3", "G4"]
    cutoff: str | datetime | pd.Timestamp
    # caller separately attests 30-bar+warmup archive continuity/history proof
    history_complete: bool | None
    synthetic_fixture: bool = False
    synthetic_scoped_receipt: object | None = None
    market_as_of: object | None = None
    approved_structure_frames: object | None = None


@dataclass
class GAdapterResult:
    status: str
    attempted: bool = False
    events: dict[str, GEvent] = field(default_factory=dict)
    reject_reasons: list[str] = field(default_factory=list)
    eligible: bool | None = None
    evidence: dict = field(default_factory=dict)


def _timestamp(value):
    """Do not silently interpret a naive timestamp as UTC."""
    try:
        t=pd.Timestamp(value)
        if pd.isna(t) or t.tz is None:
            return None
        return t.tz_convert("UTC")
    except (TypeError, ValueError, OverflowError):
        return None


def _clock_sha(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False,default=str).encode()).hexdigest()


def verify_g_execution_clock(plan, *, synthetic, actual_known_at):
    """Recheck exact adapter clock transport; never confer source authority."""
    source=plan.get("adapter_source_binding")
    evidence=plan.get("production_g_evidence")
    receipt=plan.get("g_execution_clock_evidence")
    try:
        if not isinstance(source,dict) or not isinstance(evidence,dict) or not isinstance(receipt,dict):
            return False,"G_EXECUTION_CLOCK_RECEIPT_MISSING"
        base_keys={"schema","lane","instrument_id","snapshot_id","event_id","path_id","direction","side",
                   "zone_proof_id","obstacle_proof_id","quote_proof_id","typed_cost_sha256",
                   "clock_times","actual_clock_verified","M5","actual_fill","formal_trade_eligible","receipt_sha256",
                   "obstacle_universe_sha256","selected_geometry_sha256","rr_high_reviewed","score_inputs_sha256"}
        typed_keys={"quote_prefix_sha256","quote_source_reference_sha256","cost_source_reference_sha256","live_quote_path_sha256","typed_full_quote_path_sha256"}
        typed=receipt.get("schema")=="GDT_G_EXECUTION_CLOCK_V6"
        if set(receipt)!=(base_keys|typed_keys if typed else base_keys):
            return False,"G_EXECUTION_CLOCK_RECEIPT_SHAPE_INVALID"
        if (not typed and (receipt.get("schema")!="GDT_G_EXECUTION_CLOCK_LEGACY_SYNTHETIC_V4" or not synthetic)
                or receipt["lane"]!=("SYNTHETIC_ONLY" if synthetic else "ACTUAL_SOURCE_ADAPTER_ONLY")
                or receipt["actual_clock_verified"] is not (not synthetic)
                or receipt["M5"]!="LOCKED" or receipt["actual_fill"] is not None
                or receipt["formal_trade_eligible"] is not None
                or receipt["receipt_sha256"]!=source.get("g_execution_clock_sha256")
                or receipt["receipt_sha256"]!=_clock_sha({k:v for k,v in receipt.items() if k!="receipt_sha256"})
                or evidence.get("g_execution_clock_evidence")!=receipt):
            return False,"G_EXECUTION_CLOCK_RECEIPT_BINDING_MISMATCH"
        if (any(receipt[k]!=plan.get(k) for k in ("instrument_id","snapshot_id","event_id","path_id","direction"))
                or plan.get("direction") not in {"long","short"}
                or receipt["side"]!=("ask" if plan["direction"]=="long" else "bid")
                or any(not isinstance(receipt[k],str) or not receipt[k].strip() or
                       receipt[k]!=source.get(k) or receipt[k]!=evidence.get(k)
                       for k in ("zone_proof_id","obstacle_proof_id","quote_proof_id"))):
            return False,"G_EXECUTION_CLOCK_SCOPE_MISMATCH"
        if (not synthetic and source.get("clock_scope")!="ACTUAL_EXPLICIT"
                or evidence.get("clock_scope")!=source.get("clock_scope")):
            return False,"G_EXECUTION_CLOCK_LANE_MISMATCH"
        b=plan.get("execution_binding")
        if not isinstance(b,dict) or b.get("source")!=source or b.get("cost_basis") is None or _clock_sha(b["cost_basis"])!=receipt["typed_cost_sha256"]:
            return False,"G_EXECUTION_CLOCK_TYPED_COST_BINDING_MISMATCH"
        from re import fullmatch
        # Pin the kernel's score input receipt to the adapter-emitted clock.
        # Recomputing a downstream score and source hash cannot alter it.
        score_pin=receipt["score_inputs_sha256"]
        if (score_pin is not None and (type(score_pin)is not str or fullmatch("[0-9a-f]{64}",score_pin)is None)
                or score_pin is None and plan.get("score_verified") is True
                or "score_inputs_sha256" not in source or score_pin!=source["score_inputs_sha256"]
                or score_pin!=score_input_sha256(plan.get("score_receipt"))):
            return False,"G_TYPED_SCORE_INPUT_SOURCE_BINDING_MISMATCH"
        for k in ("obstacle_universe_sha256","selected_geometry_sha256"):
            if type(receipt[k])is not str or fullmatch("[0-9a-f]{64}",receipt[k]) is None or source.get(k)!=receipt[k] or evidence.get(k)!=receipt[k]:
                return False,"G_FIRST_OBSTACLE_SELECTION_BINDING_MISMATCH"
        if (receipt["rr_high_reviewed"] is not plan.get("rr_high_reviewed")
                or source.get("rr_high_reviewed") is not receipt["rr_high_reviewed"]
                or receipt["rr_high_reviewed"] is not None and type(receipt["rr_high_reviewed"]) is not bool):
            return False,"G_HIGH_RR_REVIEW_BINDING_MISMATCH"
        if selected_geometry_sha256(b)!=receipt["selected_geometry_sha256"]:
            return False,"G_FIRST_OBSTACLE_SELECTION_BINDING_MISMATCH"
        if typed:
            def proof(x):return type(x)is str and fullmatch("[0-9a-f]{64}",x)is not None
            if not proof(receipt["quote_prefix_sha256"]):
                return False,"G_TYPED_QUOTE_PREFIX_BINDING_MISSING"
            for key in ("quote_source_reference_sha256","cost_source_reference_sha256"):
                if not proof(receipt[key]) and not (synthetic and receipt[key] is None):
                    return False,"G_TYPED_SOURCE_REFERENCE_BINDING_MISSING"
            for key in typed_keys:
                if evidence.get("typed_execution_archive",{}).get(key)!=receipt[key]:
                    return False,"G_TYPED_EXECUTION_ARCHIVE_BINDING_MISMATCH"
            full_pin=receipt["typed_full_quote_path_sha256"]
            history=source.get("typed_full_quote_history_receipt")
            if (not proof(full_pin) or history!={"status":"TYPED_FULL_QUOTE_HISTORY_VERIFIED_NO_BOUNDARY",
                    "evidence_sha256":full_pin,"actual_order_fill":None} or evidence.get("typed_full_quote_history_receipt")!=history):
                return False,"G_TYPED_FULL_QUOTE_HISTORY_BINDING_MISMATCH"
            tape=receipt["live_quote_path_sha256"]
            transport=source.get("live_quote_path_receipt")
            if tape is None:
                if transport is not None or evidence.get("live_quote_path_receipt") is not None:
                    return False,"G_TYPED_LIVE_QUOTE_SUFFIX_BINDING_MISMATCH"
            elif (not proof(tape) or not isinstance(transport,dict)
                    or transport.get("status")!="VERIFIED_NO_BOUNDARY"
                    or transport.get("evidence_sha256")!=tape
                    or transport.get("actual_order_fill") is not None
                    or evidence.get("live_quote_path_receipt")!=transport):
                return False,"G_TYPED_LIVE_QUOTE_SUFFIX_BINDING_MISMATCH"
        time_keys={"zone_as_of","signal_as_of","confirmation_as_of","zone_known_at","obstacle_known_at","confirmation_known_at",
                   "reference_at","current_at","quote_verified_at","cost_verified_at","cost_effective_at","cost_valid_through","decision_at"}
        times=receipt["clock_times"]
        if not isinstance(times,dict) or set(times)!=time_keys:
            return False,"G_EXECUTION_CLOCK_TIMES_MISSING"
        t={k:_timestamp(v) for k,v in times.items()}
        if None in t.values():return False,"G_EXECUTION_CLOCK_TIME_UNVERIFIED"
        # Compare both plan and the operator-visible archived evidence. Those
        # duplicate fields cannot silently report a substituted time.
        expected={"zone_as_of":evidence.get("zone_as_of"),"signal_as_of":plan.get("signal_time"),
                  "confirmation_as_of":plan.get("confirmation_time"),"reference_at":evidence.get("quote_reference_at"),
                  "current_at":evidence.get("quote_current_at"),"decision_at":plan.get("analysis_cutoff")}
        if (any(t[k]!=_timestamp(v) for k,v in expected.items())
                or t["signal_as_of"]!=_timestamp(evidence.get("signal_as_of"))
                or t["decision_at"]!=_timestamp(evidence.get("cutoff"))):
            return False,"G_EXECUTION_CLOCK_TRANSPORT_TIME_MISMATCH"
        # Typed archives prove *complete-through-cutoff* coverage, whereas
        # legacy synthetic endpoint-only fixtures never claim that authority.
        if typed and t["quote_verified_at"]!=t["decision_at"]:
            return False,"G_TYPED_QUOTE_COVERAGE_CLOCK_MISMATCH"
        if not (t["zone_as_of"]<t["signal_as_of"]<=t["confirmation_as_of"]
                and t["zone_as_of"]<=t["zone_known_at"]<=t["obstacle_known_at"]
                and t["signal_as_of"]<=t["obstacle_known_at"]<t["reference_at"]
                and t["confirmation_as_of"]<=t["confirmation_known_at"]<t["reference_at"]
                and t["reference_at"]<=t["current_at"]<=t["quote_verified_at"]<=t["decision_at"]
                and t["cost_effective_at"]<=t["reference_at"]<=t["current_at"]<=t["cost_valid_through"]
                and t["cost_verified_at"]<=t["decision_at"]):
            return False,"G_EXECUTION_CLOCK_CAUSAL_OR_COST_APPLICABILITY_MISMATCH"
        if synthetic:
            if actual_known_at is not None:return False,"G_EXECUTION_CLOCK_SYNTHETIC_AUTHORITY_FORBIDDEN"
        elif (t["decision_at"]>pd.Timestamp.now(tz="UTC")
              or _timestamp(actual_known_at)!=max(t[k] for k in ("zone_known_at","obstacle_known_at","quote_verified_at","cost_verified_at"))):
            return False,"G_EXECUTION_CLOCK_ACTUAL_KNOWN_AT_MISMATCH"
        return True,"G_EXECUTION_CLOCK_EXACT_TRANSPORT_VERIFIED"
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return False,"G_EXECUTION_CLOCK_RECEIPT_INVALID"


def _confirmation_quote_timing_error(row,ref):
    """Earliest possible quote cannot precede any evidenced availability."""
    publication=_timestamp(row["published_at"])
    revision=_timestamp(row["revision_published_at"]) if "revision_published_at" in row else publication
    retrieved=_timestamp(row["retrieved_at"]) if "retrieved_at" in row else revision
    if publication is None or revision is None or ref<=max(publication,revision):
        return "QUOTE_BEFORE_CONFIRMATION_PUBLICATION_OR_REVISION"
    if retrieved is None or retrieved<revision or ref<=retrieved:
        return "QUOTE_BEFORE_CONFIRMATION_RETRIEVAL"
    return None


def _finite(x, positive=False):
    if isinstance(x, bool):
        return False
    try:
        return isfinite(float(x)) and (float(x)>0 if positive else float(x)>=0)
    except (TypeError, ValueError):
        return False


def _bar_end_index(bars):
    if not isinstance(bars,pd.DataFrame) or not isinstance(bars.index,pd.DatetimeIndex) or bars.index.tz is None:
        return None
    idx=bars.index.tz_convert("UTC")
    if idx.hasnans or not idx.is_unique or not idx.is_monotonic_increasing:
        return None
    return idx


def prefix_digest(bars: pd.DataFrame, end_idx: int) -> str:
    """Stable digest of *only* the execution-bar prefix through end_idx.

    Includes canonical UTC bar-close timestamps, open/high/low/close, closed
    status and optional bar-start timestamps to bind the archive's actual input
    and not simply trust a current snapshot projected backward.
    """
    idx = _bar_end_index(bars)
    if idx is None or not isinstance(end_idx,int) or isinstance(end_idx,bool) or not 0<=end_idx<len(bars):
        raise ValueError("Invalid prefix positions/time index")
    if bars.columns.has_duplicates or not {"open","high","low","close","is_closed"}.issubset(bars.columns):
        raise ValueError("Missing or ambiguous explicit completed OHLC")
    records=[]
    for i in range(end_idx+1):
        row=bars.iloc[i]
        raw=[bars[c].iat[i] for c in ("open","high","low","close")]
        # Validate before float/canonical hex conversion: a malformed Bool
        # or text must never reproduce an authenticated numeric prefix.
        if not all(_typed_ohlc_scalar(x) for x in raw):
            raise ValueError("Invalid typed prefix prices")
        vals=[float(x) for x in raw]
        if not all(isfinite(x) and x>0 for x in vals) or row["is_closed"] not in (1,True):
            raise ValueError("Invalid prefix bars")
        if vals[1]<max(vals[0],vals[2],vals[3]) or vals[2]>min(vals[0],vals[1],vals[3]):
            raise ValueError("OHLC bounds invalid")
        start=None
        if "bar_start" in bars:
            start=_timestamp(row["bar_start"])
            if start is None or start>=idx[i] or i>0 and start<idx[i-1]:
                raise ValueError("Invalid explicit bar start")
        records.append([idx[i].isoformat(),*(float(x).hex() for x in vals),True,start.isoformat() if start is not None else None])
    return sha256(json.dumps(records,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def _blocked(reason, *, evidence=None, attempted=False):
    return GAdapterResult("BLOCKED",attempted=attempted,reject_reasons=[reason],evidence=evidence or {})


def _check_archive(archive, approved_frame, bars, idx, *, event_index, actual_deadline=None, structure_frames=None):
    """Verify historical envelope timing, same identity, and prefix hash.

    An actual archived record must pre-date the event boundary (<= its
    execution close); causal replay may be generated today but only when
    independently attested using the historical prefix. Hash proves input
    binding, not authorship; trusted upstream source/auth checks remain needed.
    """
    if archive.dataset!="v4.2-production":
        return "ARCHIVE_NOT_PRODUCTION"
    if not archive.proof_id or archive.causality_verified is not True:
        return "ARCHIVE_CAUSAL_PROOF_UNVERIFIED"
    if (archive.instrument_id,archive.timeframe)!=(approved_frame.instrument_id,approved_frame.timeframe):
        return "ARCHIVE_IDENTITY_OR_TIMEFRAME_MISMATCH"
    if type(event_index) is not int or not 0<=event_index<len(bars):
        return "ARCHIVE_INDEX_OUTSIDE_APPROVED_FRAME"
    cutoff=idx[event_index]
    asof=_timestamp(archive.as_of)
    max_input=_timestamp(archive.max_input_bar_end)
    if asof!=cutoff or max_input is None or max_input>cutoff:
        return "ARCHIVE_RETROSPECTIVE_OR_WRONG_EVENT_AS_OF"
    if actual_deadline is not None:
        from src.production.integration.pa_adapter import verify_snapshot_clock
        from src.production.structure.formal_replay import build_g_zone_archive,build_g_obstacle_archive
        if not isinstance(structure_frames,dict) or archive.provenance!="archived":
            return "ACTUAL_CLOCK_ARCHIVE_PROOF_REQUIRED"
        # Do not substitute caller's unapproved execution bars.
        frames={**structure_frames,approved_frame.timeframe:bars}
        snap=verify_snapshot_clock(archive.clock,frames,snapshot_id=approved_frame.snapshot_id,
            instrument_id=approved_frame.instrument_id,timeframe=approved_frame.timeframe,
            market_as_of=cutoff,latest_decision_at=actual_deadline)
        if snap is None or _timestamp(archive.archived_at)!=_timestamp(snap.registry_known_at):
            return "ACTUAL_CLOCK_REGISTRY_OR_AVAILABILITY_PROOF_UNVERIFIED"
        try:
            if isinstance(archive,GZoneArchive):
                expected=build_g_zone_archive(snap,bars,archive.zone.zone_id)
                if archive.zone!=expected.zone or archive.proof_id!=expected.proof_id:return "ACTUAL_CLOCK_FROZEN_ZONE_PAYLOAD_MISMATCH"
            else:
                expected=build_g_obstacle_archive(snap,bars)
                if archive.obstacles!=expected.obstacles or archive.proof_id!=expected.proof_id:return "ACTUAL_CLOCK_OBSTACLE_PAYLOAD_MISMATCH"
        except (ValueError,TypeError,KeyError,AttributeError):return "ACTUAL_CLOCK_ARCHIVE_PAYLOAD_UNVERIFIED"
    elif archive.clock is not None:return "EXPLICIT_CLOCK_MODE_REQUIRED"
    elif archive.provenance=="archived":
        recorded=_timestamp(archive.archived_at)
        if recorded is None or not max_input<=recorded<=cutoff:
            return "ARCHIVE_RECORDED_TOO_LATE_OR_UNKNOWN"
    elif archive.provenance!="causal_replay":
        return "ARCHIVE_PROVENANCE_UNSUPPORTED"
    try:
        expected=prefix_digest(bars,event_index)
    except (ValueError,TypeError,OverflowError):
        return "ARCHIVE_PREFIX_INVALID"
    if archive.prefix_sha256!=expected:
        return "ARCHIVE_PREFIX_HASH_MISMATCH"
    return None


def _quote_bucket(ts, pos, idx, bars):
    """Bind a quote to its containing execution interval, not a closed gap.

    Preserve the original (previous close, next close] convention, so
    a shared boundary belongs to the earlier bar. With an explicit start
    later than the previous close, the new bar may include its own start
    but not the intervening gap. For the next live bar (len), this contract
    has no observed close/start yet; its independent quote freshness proof
    is still required by the caller, not inferred from a presumed calendar.
    """
    if type(pos) is not int or not 0<pos<=len(idx) or ts is None:
        return False
    if not ts>idx[pos-1]:
        return False
    if pos==len(idx):
        return True
    if ts>idx[pos]:
        return False
    if "bar_start" in bars:
        start=_timestamp(bars.iloc[pos]["bar_start"])
        if start is None or ts<start:
            return False
    return True


def _typed_execution_archive(request, q, f, z, o, c, bars, idx, cutoff, explicit, scoped_verified):
    """Reconstruct the complete authorized quote suffix BEFORE quote replay.

    A complete archive cannot lose an intermediate terminal boundary merely
    because the caller supplied a recovered endpoint or omitted a tape.
    No new source or signer is admitted here: reuse the existing typed
    production snapshot, quote archive and effective cost verification.
    """
    from .automatic_strategy import (_quote_prefix,_cost,_first_after,_bar_known_at,
                                     _pa_live_quote_suffix,_hash,QuoteArchiveInput,TimedCostInput)
    from .pa_adapter import verify_snapshot_clock
    from math import isclose
    a,t=q.quote_archive,q.timed_cost
    synthetic=request.synthetic_fixture is True
    if not isinstance(a,QuoteArchiveInput) or not isinstance(t,TimedCostInput):
        raise ValueError("G_TYPED_EXECUTION_ARCHIVES_MISSING")
    if not synthetic and not explicit:
        raise ValueError("G_TYPED_ACTUAL_TWO_CLOCKS_REQUIRED")
    df=_quote_prefix(a,{"instrument_id":f.instrument_id},f.timeframe,cutoff,synthetic)
    tick=float(request.tick_size)
    for row in df[["bid","ask"]].itertuples(index=False,name=None):
        if any(not isinstance(v,Real) or isinstance(v,bool) or not _finite(v,positive=True)
               or not isclose(float(v)/tick,round(float(v)/tick),rel_tol=0.,abs_tol=1e-7) for v in row):
            raise ValueError("G_TYPED_QUOTE_OFF_VERIFIED_TICK_GRID")
    # Recompute the technical confirmation with no quotes/costs, exactly as
    # the automatic bridge does, rather than deriving it from a caller tape.
    technical=replay_g(bars,z.zone,o.obstacles,instrument=f.symbol,timeframe=f.timeframe,
                       tick_size=tick,obstacles_complete=(o.complete is True or scoped_verified),history_complete=True)[request.path]
    ci=technical.confirmation_idx
    if technical.signal_idx!=o.signal_index or type(ci)is not int or not 0<=ci<len(idx):
        raise ValueError("G_TYPED_ORIGINAL_CONFIRMATION_UNVERIFIED")
    clock=q.confirmation_clock
    if explicit:
        if not isinstance(request.approved_structure_frames,dict):
            raise ValueError("G_TYPED_CONFIRMATION_STRUCTURE_FRAMES_MISSING")
        frames={**request.approved_structure_frames,f.timeframe:bars}
        # Same original consumption deadline as the independently verified
        # Native confirmation; a later current snapshot cannot revise it.
        deadline=_timestamp(bars.iloc[ci+1].get("bar_start"))if ci+1<len(idx)else cutoff
        if deadline is None or deadline>cutoff:raise ValueError("G_TYPED_CONFIRMATION_DEADLINE_UNVERIFIED")
        snap=verify_snapshot_clock(clock,frames,snapshot_id=f.snapshot_id,
            instrument_id=f.instrument_id,timeframe=f.timeframe,market_as_of=idx[ci],latest_decision_at=deadline)
        if snap is None:raise ValueError("G_TYPED_CONFIRMATION_CLOCK_UNVERIFIED")
    elif clock is not None:
        raise ValueError("G_TYPED_CONFIRMATION_CLOCK_REQUIRES_EXPLICIT_MODE")
    known=_bar_known_at(bars,ci,explicit_clock=explicit,decision_clock=clock if explicit else None)
    at=_first_after(df,a,known);side=q.side;d="long" if side=="ask" else "short"
    w,l=_cost(t,a,df,at,cutoff,f.instrument_id,d,synthetic)
    qq=q.quote
    if (qq.quote_source!=a.source or qq.cost_basis!=t.basis or qq.cost_source!=t.basis.source
          or _timestamp(q.reference_at)!=at or _timestamp(q.current_at)!=df.index[-1]
          or _timestamp(q.verified_at)!=_timestamp(a.verified_at)
          or _timestamp(q.cost_verified_at)!=_timestamp(t.verified_at)
          or _timestamp(q.cost_effective_at)!=_timestamp(t.effective_from)
          or _timestamp(q.cost_valid_through)!=_timestamp(t.valid_through)
          or qq.reference_price!=float(df.loc[at,side]) or qq.current_price!=float(df.iloc[-1][side])
          or qq.c_win!=w or qq.c_loss!=l
          or (q.reference_bid,q.reference_ask)!=(float(df.loc[at,"bid"]),float(df.loc[at,"ask"]))
          or (q.current_bid,q.current_ask)!=(float(df.bid.iloc[-1]),float(df.ask.iloc[-1]))):
        raise ValueError("G_TYPED_QUOTE_OR_COST_CONTEXT_MISMATCH")
    tape=_pa_live_quote_suffix(df,a,known,idx[-1],cutoff)
    if df.index[-1]>max(known,idx[-1]) and tape is None:
        raise ValueError("G_TYPED_LIVE_QUOTE_COVERAGE_MISSING")
    full_tape=_pa_live_quote_suffix(df,a,known,known,cutoff)
    if full_tape is None:raise ValueError("G_TYPED_FULL_QUOTE_HISTORY_MISSING")
    source={"quote_prefix_sha256":_hash([(str(stamp),float(r.bid),float(r.ask))for stamp,r in df.iterrows()]),
            "quote_source_reference_sha256":_clock_sha(a.source_reference)if a.source_reference else None,
            "cost_source_reference_sha256":_clock_sha(t.source_reference)if t.source_reference else None,
            "live_quote_path_sha256":tape.evidence_sha256 if tape is not None else None,
            "typed_full_quote_path_sha256":full_tape.evidence_sha256}
    return replace(q,live_quote_path=tape,live_confirmation_known_at=known),source,known,full_tape


def run_g_adapter(request: GAdapterInput | None) -> GAdapterResult:
    """Check causal/approved inputs, replay and return only the requested path.

    Missing input is NOT_RUN, rejected evidence is BLOCKED. An attempted
    valid replay yields COMPLETE (eligible only if original G hard gates pass)
    or BLOCKED if the replay disagrees with the historical archived signal or
    fails. Upstream enumerates all historical candidate zones/path-specific
    records: one successful result neither proves exhaustive scan nor actual
    market trading was successful.
    """
    if request is None:
        return GAdapterResult("NOT_RUN",reject_reasons=["NO_FORMAL_G_INPUT"])
    cutoff=_timestamp(request.cutoff)
    if cutoff is None:
        return _blocked("CUTOFF_TIMEZONE_UNVERIFIED")
    market=cutoff if request.market_as_of is None else _timestamp(request.market_as_of)
    explicit=request.market_as_of is not None
    if market is None or market>cutoff or (explicit and cutoff>pd.Timestamp.now(tz="UTC")):
        return _blocked("ACTUAL_DECISION_CLOCK_INVALID")
    path=request.path
    if path not in {"G1","G2","G3","G4"}:
        return _blocked("UNSUPPORTED_G_PATH")
    if request.frame is None or request.zone is None or request.obstacles is None or request.quote is None or request.common is None:
        return _blocked("MISSING_APPROVED_FRAME_ZONE_OBSTACLES_QUOTE_OR_COMMON_EVIDENCE")
    f,z,o,q,c=request.frame,request.zone,request.obstacles,request.quote,request.common
    bars=f.bars
    evidence={"snapshot_id":f.snapshot_id,"instrument_id":f.instrument_id,"symbol":f.symbol,"data_source":f.source_id,"zone_proof_id":z.proof_id,
              "obstacle_proof_id":o.proof_id,"quote_proof_id":q.proof_id,"path":path,"cutoff":cutoff.isoformat()}
    def blocked(reason,attempted=False):
        from .formal_rr_join import unknown
        evidence['formal_path_rr_evidence']=unknown(path,reason,synthetic=request.synthetic_fixture is True)
        return _blocked(reason,evidence=evidence,attempted=attempted)
    if not(f.dataset=="v4.2-production" and f.approved is True and
           f.identity_verified is True and f.continuity_verified is True and
           f.timestamp_semantics_verified is True and f.freshness_verified is True and
           f.snapshot_id and f.instrument_id and f.symbol and f.source_id):
        return blocked("PRODUCTION_FRAME_NOT_APPROVED_OR_PROOF_MISSING")
    approved_at=_timestamp(f.approved_as_of)
    idx=_bar_end_index(bars)
    if idx is None or len(idx)<30 or not {"open","high","low","close","is_closed"}.issubset(bars):
        return blocked("MISSING_CHRONOLOGICAL_COMPLETED_FRAME_OR_30_BAR_HISTORY")
    if approved_at is None or not idx[-1]<=approved_at<=cutoff or idx[-1]>market:
        return blocked("FRAME_AFTER_CUTOFF_OR_APPROVAL_MISMATCH")
    try:
        prefix_digest(bars,len(bars)-1)
    except (ValueError,TypeError,OverflowError):
        return blocked("FRAME_OHLC_OR_COMPLETION_REJECTED")
    if explicit:
        if "published_at" not in bars:return blocked("ACTUAL_FRAME_AVAILABILITY_PROOF_MISSING")
        for i,(_,row) in enumerate(bars.iterrows()):
            pub=_timestamp(row["published_at"]);rev=_timestamp(row["revision_published_at"]) if "revision_published_at" in bars else pub
            if None in (pub,rev) or not idx[i]<=pub<=rev<=approved_at:return blocked("ACTUAL_FRAME_PUBLICATION_OR_REVISION_UNVERIFIED")
            if "retrieved_at" in bars:
                ret=_timestamp(row["retrieved_at"])
                if ret is None or not rev<=ret<=approved_at:return blocked("ACTUAL_FRAME_RETRIEVAL_UNVERIFIED")
    elif "published_at" in bars:
        # Legacy close-time fixture path does not implicitly allow lag.
        for i,(_,row) in enumerate(bars.iterrows()):
            pub=_timestamp(row["published_at"]);rev=_timestamp(row["revision_published_at"]) if "revision_published_at" in bars else pub
            if pub!=idx[i] or rev!=idx[i]:return blocked("DELAYED_OR_UNVERIFIED_PUBLICATION_REQUIRES_EXPLICIT_CLOCK")
    if request.history_complete is not True:
        return blocked("HISTORICAL_REPLAY_OR_WARMUP_NOT_VERIFIED")
    if f.timeframe not in {"D1","H4"} or not _finite(request.tick_size,positive=True):
        return blocked("TIMEFRAME_OR_TICK_UNVERIFIED")
    if not(c.quality in {"S","A","B"} and c.necessary_checks is not None and
           len(c.necessary_checks)==5 and all(x is True for x in c.necessary_checks) and
           c.direction_allowed is True and c.protection_reasonable is True and
           c.liquidity_valuation_ok is True and c.path_conflict_free is True and
           q.special_fields_verified is True):
        return blocked("COMMON_OR_SPECIAL_FIELD_EVIDENCE_UNVERIFIED")
    # A frozen version is part of the event's immutable identity. Unknown
    # placeholders (including booleans, zero, and explicit sentinel text)
    # are not version identifiers; use the same contract as the PA adapter.
    version=z.zone.version
    version_known=(type(version) is int and version>=1 or isinstance(version,str)
                   and bool(version.strip()) and version.strip().upper() not in
                   {"UNKNOWN","N/A","NA","NONE","NULL","NOT_RUN","UNVERIFIED","MISSING"})
    if (z.zone.valid is not True or not _finite(z.zone.formal_stars,positive=True) or
        z.zone.formal_stars not in {3.5,4,4.5,5} or not isinstance(z.zone.zone_id,str) or
        not z.zone.zone_id.strip() or not version_known or
        not _finite(z.zone.lower,positive=True) or not _finite(z.zone.upper,positive=True) or
        z.zone.lower>z.zone.upper):
        return blocked("HISTORICAL_ZONE_VALIDITY_OR_MW_LINK_UNVERIFIED")
    compatible=(z.zone.role=="support" and path in ("G1","G4")) or (z.zone.role=="resistance" and path in ("G2","G3"))
    if not compatible:
        return blocked("ARCHIVED_ZONE_ROLE_PATH_MISMATCH")
    if explicit:
        # No independently proven intrabar initial touch is provided by this
        # contract. Only a prior version available by first possible touch
        # (following execution bar start) has proven chronology.
        zi=z.zone.frozen_idx
        if type(zi) is not int or not 0<=zi<len(idx)-1 or "bar_start" not in bars:
            return blocked("PRE_TOUCH_ACTUAL_CLOCK_UNKNOWN")
        first_possible=_timestamp(bars.iloc[zi+1]["bar_start"])
        if first_possible is None:return blocked("PRE_TOUCH_ACTUAL_CLOCK_UNKNOWN")
        if z.clock is not None:
            actual_prior=_timestamp(getattr(z.clock,"decision_at",None))
            if actual_prior is None or actual_prior>first_possible:
                # No more precise independently mapped touch time is in this
                # API; this is unresolved timing evidence, not a signal fail.
                return blocked("PRE_TOUCH_ACTUAL_CLOCK_UNKNOWN")
    else:first_possible=None
    reject=_check_archive(z,f,bars,idx,event_index=z.zone.frozen_idx,actual_deadline=first_possible,
        structure_frames=request.approved_structure_frames)
    if reject:
        return blocked("ZONE_"+reject)
    if type(o.signal_index) is not int or o.signal_index<=z.zone.frozen_idx:
        return blocked("SIGNAL_NOT_AFTER_FROZEN_ZONE")
    reject=_check_archive(o,f,bars,idx,event_index=o.signal_index,actual_deadline=cutoff if explicit else None,
        structure_frames=request.approved_structure_frames)
    if reject:
        return blocked("OBSTACLE_SET_"+reject)
    if explicit:
        # The original signal-root structure—not a caller's current or
        # string-substituted trend—supplies the independent environment score.
        try:
            from .formal_v2_clock import V2SnapshotClockEvidence,verify_actual_clock
            snap=(verify_actual_clock(o.clock,{**request.approved_structure_frames,f.timeframe:bars},
                    snapshot_id=f.snapshot_id,instrument_id=f.instrument_id,timeframe=f.timeframe,
                    market_as_of=o.as_of,latest_decision_at=cutoff) if type(o.clock)is V2SnapshotClockEvidence else o.clock.snapshot)
            expected_environment=dict(snap.direction_by_tf)
        except (TypeError,AttributeError,ValueError):
            return blocked("ACTUAL_SIGNAL_ENVIRONMENT_SNAPSHOT_MISSING")
        if not isinstance(request.environment,dict) or request.environment!=expected_environment:
            return blocked("SIGNAL_ENVIRONMENT_SNAPSHOT_MISMATCH")
    scoped_verified=False
    if request.synthetic_scoped_receipt is not None:
        # This isolated synthetic receipt is not a global obstacle signer.
        # It is issued only by the direct in-process independently recomputed
        # raw decision bridge, bound to this exact request and nearest scope.
        from src.production.integration.automatic_strategy import _validate_synthetic_scoped_g_input
        scoped_verified=(request.synthetic_fixture is True and o.complete is not True
                         and _validate_synthetic_scoped_g_input(request))
        if not scoped_verified:return blocked("SYNTHETIC_SCOPED_PROOF_INVALID_OR_WRONG_LANE")
        evidence.update(synthetic_scope_only=True,
                        synthetic_scope_receipt_sha256=request.synthetic_scoped_receipt.proof_sha256)
    if o.complete is not True and not scoped_verified:
        return blocked("FIRST_OBSTACLE_UNIVERSE_INCOMPLETE")
    ids=set()
    for obstacle in o.obstacles:
        if (not typed_obstacle_id(obstacle.obstacle_id) or obstacle.obstacle_id in ids or
            type(obstacle.available_idx) is not int or not 0<=obstacle.available_idx<=o.signal_index or
            obstacle.valid is not True or obstacle.evidence_verified is not True or
            obstacle.role not in {"support","resistance","both"} or
            obstacle.kind not in {"horizontal","density","trendline","channel","gap","role_conversion"} or
            # A complete independently reviewed archive contains low-rated
            # horizontal structures too. The frozen replay kernel excludes
            # known <3-star horizontals from target selection; dropping the
            # whole archive would turn an audited exclusion into UNKNOWN.
            (obstacle.kind=="horizontal" and
                (not isinstance(obstacle.stars,Real) or not _finite(obstacle.stars))) or
            not typed_obstacle_bounds(obstacle.lower,obstacle.upper)):
            return blocked("OBSTACLE_UNKNOWN_RETROSPECTIVE_DUPLICATE_OR_INVALID")
        ids.add(obstacle.obstacle_id)
    # Quotes are bound by actual source, side, observed times and historical
    # validity of applicable cost evidence; never default missing costs to zero.
    if (q.dataset!="v4.2-production" or not q.proof_id or
        (q.instrument_id,q.timeframe)!=(f.instrument_id,f.timeframe) or
        q.side!=("ask" if path in ("G1","G3") else "bid") or
        q.freshness_verified is not True):
        return blocked("QUOTE_SCOPE_SIDE_FRESHNESS_OR_PROVENANCE_UNVERIFIED")
    qq=q.quote
    if (qq.quote_verified is not True or qq.reference_is_first is not True or
        qq.costs_verified is not True or not qq.quote_source or not qq.cost_source or
        not _finite(qq.reference_price,positive=True) or not _finite(qq.current_price,positive=True) or
        not _finite(qq.c_win) or not _finite(qq.c_loss)):
        return blocked("ACTUAL_QUOTE_REFERENCE_OR_COSTS_UNVERIFIED")
    from src.production.costs import validate_cost_basis,review_cost_basis,quote_cost_endpoint_verified
    cost_opts=dict(expected_win=qq.c_win,expected_loss=qq.c_loss,expected_source=qq.cost_source,
        instrument_id=f.instrument_id,direction="long" if path in ("G1","G3") else "short")
    review=review_cost_basis(qq.cost_basis,**cost_opts)
    if validate_cost_basis(qq.cost_basis,allow_synthetic=request.synthetic_fixture is True,**cost_opts) is not True:
        return blocked("TYPED_ACTUAL_COST_BASIS_UNVERIFIED")
    evidence.update({"cost_evidence_kind":review.evidence_kind,"cost_review_status":review.status,
                     "synthetic_fixture":request.synthetic_fixture is True})
    ref,cur,verified=_timestamp(q.reference_at),_timestamp(q.current_at),_timestamp(q.verified_at)
    cost_verified,cost_from,cost_to=map(_timestamp,(q.cost_verified_at,q.cost_effective_at,q.cost_valid_through))
    if any(x is None for x in (ref,cur,verified,cost_verified,cost_from,cost_to)):
        return blocked("QUOTE_OR_COST_TIMESTAMP_UNVERIFIED")
    if explicit:
        sd=_timestamp(o.clock.decision_at)
        if sd is None or ref<=sd:return blocked("QUOTE_PRECEDES_ACTUAL_SIGNAL_DECISION")
        latest=bars.iloc[-1]
        available=_timestamp(latest.get("retrieved_at",latest.get("revision_published_at",latest.get("published_at"))))
        if available is None or cur<available:return blocked("CURRENT_QUOTE_PRECEDES_LAST_BAR_AVAILABILITY")
    if not idx[o.signal_index]<ref<=cur<=verified<=cutoff or cur<idx[-1]:
        return blocked("QUOTE_RETROSPECTIVE_STALE_OR_AFTER_CUTOFF")
    if not (cost_from<=ref<=cur<=cost_to and cost_verified<=cutoff):
        return blocked("COST_EVIDENCE_NOT_APPLICABLE_AS_OF")
    if not _quote_bucket(ref,qq.reference_idx,idx,bars) or not _quote_bucket(cur,qq.current_idx,idx,bars):
        return blocked("QUOTE_TIME_TO_EXECUTION_BAR_INDEX_MISMATCH")
    # A quote attested as at-open is used to prove same-bar path ordering by
    # replay_g. If the bar supplies explicit start timestamps enforce equality.
    if qq.reference_at_open is True and qq.reference_idx<len(bars) and "bar_start" in bars:
        start=_timestamp(bars.iloc[qq.reference_idx]["bar_start"])
        if start is None or ref!=start:
            return blocked("FIRST_QUOTE_AT_OPEN_CLAIM_MISMATCH")
    if not explicit and request.synthetic_fixture is not True:
        return blocked("ACTUAL_TWO_CLOCK_RECEIPT_REQUIRED_FOR_PRODUCTION")
    # The same fixed typed basis must be applicable at both endpoints.
    # Actual requests cannot omit either pair. Old synthetic fixtures that
    # never claim endpoint evidence remain a separate legacy test lane.
    endpoints={"reference_bid":q.reference_bid,"reference_ask":q.reference_ask,
               "current_bid":q.current_bid,"current_ask":q.current_ask}
    claimed_reference=any(v is not None for v in (q.reference_bid,q.reference_ask))
    claimed_current=any(v is not None for v in (q.current_bid,q.current_ask))
    require_pair=request.synthetic_fixture is not True or claimed_reference
    if require_pair or claimed_current:
        if not quote_cost_endpoint_verified(q.current_bid,q.current_ask,qq.current_price,
                    side=q.side,observed_spread=qq.cost_basis.observed_spread):
            return blocked("CURRENT_QUOTE_COST_SPREAD_OR_SIDE_UNVERIFIED")
    if require_pair:
        if not quote_cost_endpoint_verified(q.reference_bid,q.reference_ask,qq.reference_price,
                    side=q.side,observed_spread=qq.cost_basis.observed_spread):
            return blocked("REFERENCE_QUOTE_COST_SPREAD_OR_SIDE_UNVERIFIED")
        evidence["quote_cost_endpoints"]=endpoints
    if qq.live_quote_path is not None or qq.typed_full_quote_path is not None:
        return blocked("LIVE_QUOTE_PATH_MUST_BIND_OUTER_ARCHIVE")
    typed_claim=(q.quote_archive is not None or q.timed_cost is not None or q.confirmation_clock is not None)
    typed_archive=None;typed_known=None;typed_full=None
    if typed_claim or request.synthetic_fixture is not True:
        try:
            q,typed_archive,typed_known,typed_full=_typed_execution_archive(request,q,f,z,o,c,bars,idx,cutoff,explicit,scoped_verified)
            evidence["typed_execution_archive"]=typed_archive
        except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError) as e:
            reason=str(e)
            return blocked(reason if reason.startswith("G_TYPED_") else "G_TYPED_EXECUTION_ARCHIVE_UNVERIFIED",attempted=True)
    if q.live_quote_path is not None or typed_full is not None:
        qq=replace(qq,live_quote_path=q.live_quote_path,live_reference_at=ref,live_current_at=cur,
            live_current_bid=q.current_bid,live_current_ask=q.current_ask,
            live_confirmation_known_at=q.live_confirmation_known_at,live_cutoff=cutoff,typed_full_quote_path=typed_full)
    try:
        result=replay_g(bars,z.zone,o.obstacles,instrument=f.symbol,timeframe=f.timeframe,
                        tick_size=float(request.tick_size),quote=qq,common=c,
                        environment=request.environment,obstacles_complete=(o.complete is True or scoped_verified),history_complete=True)
        event=result[path]
    except (KeyError, ValueError, TypeError, IndexError, ArithmeticError) as e:
        return blocked("G_REPLAY_FAILED:"+type(e).__name__,attempted=True)
    if event.signal_idx!=o.signal_index:
        return blocked("REPLAY_SIGNAL_DISAGREES_WITH_ARCHIVED_OBSTACLE_AS_OF",attempted=True)
    # Exact post-confirm quote check must be after the *actual* reconstructed
    # confirming close. Never treat a quote after trigger but before confirms
    # as legitimate. Pending/failed G events may have no confirmation at all.
    if event.confirmation_idx is not None:
        if ref<=idx[event.confirmation_idx] or qq.reference_idx<=event.confirmation_idx:
            return blocked("QUOTE_NOT_AFTER_ACTUAL_CONFIRMATION",attempted=True)
        if explicit:
            row=bars.iloc[event.confirmation_idx]
            timing_error=_confirmation_quote_timing_error(row,ref)
            if timing_error:return blocked(timing_error,attempted=True)
            if q.live_quote_path is not None:
                available=_timestamp(row.get("retrieved_at",row.get("revision_published_at",row.get("published_at"))))
                known=_timestamp(q.live_confirmation_known_at)
                if available is None or known is None or known<available:
                    return blocked("LIVE_QUOTE_PATH_CONFIRMATION_AVAILABILITY_MISMATCH",attempted=True)
    if q.live_quote_path is not None:
        transition=next((t for t in reversed(event.transitions)
                         if t.get("interpretation")=="TECHNICAL_BOUNDARY_OBSERVATION_NOT_FILL"),None)
        evidence["live_quote_path_receipt"]={
            "status":("VERIFIED_NO_BOUNDARY" if "LIVE_QUOTE_PATH_VERIFIED_NO_BOUNDARY" in event.flags
                      else transition["state"] if transition else "NOT_RUN_PRIOR_LIFECYCLE_OR_GATE"),
            "evidence_sha256":getattr(q.live_quote_path,"evidence_sha256",None),
            "actual_order_fill":None}
    if typed_full is not None:
        conflict=next((x for x in reversed(event.transitions) if x.get("interpretation")=="TYPED_FULL_QUOTE_HISTORY_NOT_FILL"),None)
        evidence["typed_full_quote_history_receipt"]={"status":("TYPED_FULL_QUOTE_HISTORY_VERIFIED_NO_BOUNDARY"
             if "TYPED_FULL_QUOTE_HISTORY_VERIFIED_NO_BOUNDARY" in event.flags else conflict["state"] if conflict else "NOT_RUN_PRIOR_LIFECYCLE_OR_GATE"),
             "evidence_sha256":typed_full.evidence_sha256,"actual_order_fill":None}
    if event.eligible is True and (event.confirmation_idx is None or event.gates.get("quote") is not True or
                                   event.gates.get("cost") is not True or event.common_pass is not True):
        return blocked("REPLAY_RETURNED_ELIGIBLE_WITHOUT_ALL_HARD_GATES",attempted=True)
    evidence.update({"signal_index":o.signal_index,"signal_as_of":idx[o.signal_index].isoformat(),
                     "obstacle_search_origin":float(bars.iloc[o.signal_index].close),
                     "zone_freeze_index":z.zone.frozen_idx,"zone_as_of":idx[z.zone.frozen_idx].isoformat(),
                     "quote_reference_at":ref.isoformat(),"quote_current_at":cur.isoformat(),
                     "market_as_of":market.isoformat(),"last_complete_index":len(bars)-1,
                     "clock_scope":"ACTUAL_EXPLICIT" if explicit else "EXACT_CLOSE_LEGACY"})
    # Runtime status is distinct from qualification; UNKNOWN/WAIT_* cannot
    # be reinterpreted as a verified formal pass.
    from .formal_rr_join import classify_bound_plan
    # Full source gate above establishes actual snapshot and quote/cost
    # applicability clocks. Synthetic scoped target proofs are not full
    # obstacle authority, even though their local path math is evaluable.
    timing=None
    if explicit:
        timing={'zone_known_at':z.clock.decision_at,'obstacle_known_at':o.clock.decision_at,
                'reference_at':ref,'current_at':cur,'quote_verified_at':verified,
                'cost_verified_at':cost_verified,'cost_effective_at':cost_from,
                'cost_valid_through':cost_to,'decision_at':cutoff}
    if event.confirmation_idx is not None and event.rr_net is not None:
        confirmation=idx[event.confirmation_idx]
        confirmation_known=confirmation
        if typed_known is not None:
            confirmation_known=typed_known
        elif explicit:
            row=bars.iloc[event.confirmation_idx]
            confirmation_known=_timestamp(row.get("retrieved_at",row.get("revision_published_at",row["published_at"])))
        clocks={**(timing if timing is not None else {
                'zone_known_at':idx[z.zone.frozen_idx],'obstacle_known_at':idx[o.signal_index],
                'reference_at':ref,'current_at':cur,'quote_verified_at':verified,
                'cost_verified_at':cost_verified,'cost_effective_at':cost_from,'cost_valid_through':cost_to,
                'decision_at':cutoff}),
                'zone_as_of':idx[z.zone.frozen_idx],'signal_as_of':idx[o.signal_index],
                'confirmation_as_of':confirmation,'confirmation_known_at':confirmation_known}
        # Re-select the first obstacle from the independently validated full
        # signal-time archive, using the exact frozen search instead of a
        # downstream plan's target. The emitted digest is not an external signer.
        from src.production.g import _first_obstacle
        geometry=event.target_geometry or {}
        try:
            target,oid,gate,_=_first_obstacle(o.obstacles,z.zone,event.direction,o.signal_index,
                    float(bars.iloc[o.signal_index].close),geometry['atr20_before_signal'],geometry['target_buffer'],o.complete is True or scoped_verified)
            selected=next(x for x in o.obstacles if x.obstacle_id==oid)
            if (gate is not True or target!=event.target or oid!=event.target_obstacle or oid!=geometry['obstacle_id']
                or geometry['lower']!=selected.lower or geometry['upper']!=selected.upper or geometry['kind']!=selected.kind
                or geometry['role']!=selected.role or geometry['stars']!=selected.stars or geometry['available_idx']!=selected.available_idx):
                return blocked("G_FIRST_OBSTACLE_SELECTION_MISMATCH",attempted=True)
            selection={"obstacle_universe_sha256":obstacle_archive_sha256(o.obstacles),
                       "selected_geometry_sha256":selected_geometry_sha256({"first_obstacle":geometry,
                            "entry":event.effective_entry,"stop":event.stop,"target":event.target})}
        except (KeyError,ValueError,TypeError,AttributeError,StopIteration,ArithmeticError):
            return blocked("G_FIRST_OBSTACLE_SELECTION_UNPROVED",attempted=True)
        evidence.update(selection)
        receipt={"schema":"GDT_G_EXECUTION_CLOCK_V6" if typed_archive is not None else "GDT_G_EXECUTION_CLOCK_LEGACY_SYNTHETIC_V4",
                 "lane":"SYNTHETIC_ONLY" if request.synthetic_fixture is True else "ACTUAL_SOURCE_ADAPTER_ONLY",
                 "instrument_id":f.instrument_id,"snapshot_id":f.snapshot_id,"event_id":event.event_id,
                 "path_id":path,"direction":event.direction,"side":q.side,
                 "zone_proof_id":z.proof_id,"obstacle_proof_id":o.proof_id,"quote_proof_id":q.proof_id,
                 "typed_cost_sha256":_clock_sha((event.execution_costs or {}).get("cost_basis")),
                 "score_inputs_sha256":score_input_sha256(event.score_receipt),
                 "clock_times":{k:_timestamp(v).isoformat() for k,v in clocks.items()},
                 "actual_clock_verified":explicit and request.synthetic_fixture is not True,"M5":"LOCKED",
                 "actual_fill":None,"formal_trade_eligible":None,"rr_high_reviewed":event.gates.get("rr_gt8")}
        receipt.update(selection)
        if typed_archive is not None:receipt.update(typed_archive)
        receipt["receipt_sha256"]=_clock_sha(receipt)
        evidence["g_execution_clock_evidence"]=receipt
    plan=decision_plan_from_g_event(event,evidence=evidence)
    evidence['formal_path_rr_evidence']=classify_bound_plan(plan,
        synthetic=request.synthetic_fixture is True,obstacle_complete=o.complete is True and not scoped_verified,
        protection_verified=event.gates.get('protection_reasonable') is True and event.gates.get('price_order') is True,
        entry_reference_verified=event.gates.get('quote') is True,
        cost_review_status=review.status,source_clock_verified=explicit,clock_times=timing)
    return GAdapterResult("COMPLETE",attempted=True,events={path:event},eligible=event.eligible,evidence=evidence)


def decision_plan_from_g_event(event: GEvent, *, evidence: dict | None = None) -> dict:
    """Map one independently evaluated G event into Chapter 32 decision facts.

    Does not set hard booleans from confidence scores or synthesize quotes.
    Unverified/missing facts remain None. A blocked/invalid/waiting G path is
    not a reason to modify the independent PA plan. No price stitching.
    For production supply only events returned by the verified G adapter;
    source proof IDs are retained by the caller alongside the decision.
    """
    gates=event.gates
    path_unknown="PATH_UNKNOWN" in event.flags
    status="PATH_UNKNOWN" if path_unknown else event.status
    ready=gates.get("formal_score_ready") is True
    # Verified current reference but below score is not a missing/failed
    # lifecycle. Use CURRENT for that independent known threshold rejection.
    if ready and status=="WAIT_ENTRY":status="CURRENT"
    elif (status=="WAIT_ENTRY" and event.confirmation_idx is not None
          and (gates.get("quote") is not True or gates.get("cost") is not True)):
        status="UNKNOWN"
    rr_verified=AND(gates.get("quote"),gates.get("cost"),gates.get("price_order"))
    source={k:(evidence or {}).get(k) for k in ("zone_proof_id","obstacle_proof_id","quote_proof_id","clock_scope","cost_review_status")}
    if (evidence or {}).get("g_execution_clock_evidence") is not None:
        source["g_execution_clock_sha256"]=evidence["g_execution_clock_evidence"]["receipt_sha256"]
        for k in ("obstacle_universe_sha256","selected_geometry_sha256","rr_high_reviewed"):
            source[k]=evidence["g_execution_clock_evidence"][k]
    if (evidence or {}).get("quote_cost_endpoints") is not None:
        source["quote_cost_endpoints"]=dict(evidence["quote_cost_endpoints"])
    if (evidence or {}).get("live_quote_path_receipt") is not None:
        source["live_quote_path_receipt"]=dict(evidence["live_quote_path_receipt"])
    if (evidence or {}).get("typed_full_quote_history_receipt") is not None:
        source["typed_full_quote_history_receipt"]=dict(evidence["typed_full_quote_history_receipt"])
    # The open-bar terminal sentinel is not a newly completed execution bar.
    last_status=event.last_status_idx
    last_complete=(evidence or {}).get("last_complete_index")
    if type(last_complete) is int and last_status is not None:last_status=min(last_status,last_complete)

    source["score_inputs_sha256"]=score_input_sha256(event.score_receipt)
    geometry=event.target_geometry or {}
    # Bind the independently verified execution-prefix close to the exact
    # obstacle search performed inside replay_g. The first executable quote
    # may be later and is never a substitute for the frozen search origin.
    source["obstacle_search_origin"]=(evidence or {}).get("obstacle_search_origin")
    source["obstacle_search_origin_kind"]="FROZEN_SIGNAL_CLOSE"
    source["obstacle_signal_index"]=(evidence or {}).get("signal_index")
    atr=geometry.get("atr20_before_signal")
    stop_atr=(abs(event.effective_entry-event.stop)/atr if event.timeframe=="D1"
              and _finite(event.effective_entry,positive=True) and _finite(event.stop,positive=True)
              and _finite(atr,positive=True) else None)
    active_now=None if status=="UNKNOWN" else status in {"ELIGIBLE","CURRENT"}
    quote_fact=True if gates.get("quote") is True else None
    cost_fact=True if gates.get("cost") is True else None
    plan={
        "method":"G", "path":event.path,"path_id":event.path, "status":status,
        "instrument_id":(evidence or {}).get("instrument_id"),"symbol":event.instrument,
        "snapshot_id":(evidence or {}).get("snapshot_id"),"analysis_cutoff":(evidence or {}).get("cutoff"),
        "cost_evidence_kind":(evidence or {}).get("cost_evidence_kind"),"synthetic_fixture":(evidence or {}).get("synthetic_fixture",False),
        "g_lifecycle_status":event.status, "direction":event.direction,
        "confirmed_age_bars":(last_status-event.confirmation_idx
                              if event.confirmation_idx is not None and last_status is not None else None),
        "timeframe":event.timeframe, "event_id":event.event_id,
        "zone_id":event.zone_id,"zone_version":event.zone_version,
        "zone_lower":event.zone_lower,"zone_upper":event.zone_upper,
        "zone_stars":event.zone_stars,
        "signal_time":event.signal_time,"confirmation_time":event.confirmation_time,
        "entry_type":"post_confirmation_quote","confirmation_boundary":event.confirmation_boundary,
        "entry":event.effective_entry,"stop":event.stop,"target":event.target,
        "rr_standard":event.rr_standard,"rr_plan":event.rr_plan,"rr_best":event.rr_best,
        "rr_current":event.rr_current if gates.get("quote") is True else None,
        "rr_net":event.rr_net if rr_verified is True else None,
        "rr_estimated":event.rr_net if rr_verified is not True else None,"quote_verified":quote_fact,
        "cost_verified":cost_fact,"rr_high_reviewed":gates.get("rr_gt8"),
        "score":event.score if ready else None,"score_verified":ready,
        "score_details":{"score":event.score,**event.score_breakdown} if ready else None,
        "score_receipt":event.score_receipt or None,"observation_score":event.score,
        "observation_score_details":dict(event.score_breakdown),
        "score_status":"INDEPENDENT_AWARDED" if ready else "OBSERVATION_ONLY_FORMAL_SCORE_UNAVAILABLE",
        "first_obstacle_id":event.target_obstacle,"adapter_source_binding":source,
        "stop_distance_d1_atr":stop_atr,
        "common":{
            "data_quality":gates.get("data_quality"),
            "checks_5_of_5":gates.get("five_necessary_checks"),
            "effective_mw_zone":gates.get("zone"),
            "direction_known":event.direction in {"long","short"},
            "entry_verified":quote_fact,
            "stop_valid":AND(gates.get("protection_reasonable"),gates.get("price_order")),
            "target_verified":AND(gates.get("target"),gates.get("price_order")),
            "rr_current_net":AND(gates.get("rr"),gates.get("rr_gt8")),
            "active_lifecycle":AND(gates.get("active"),active_now),
            "path_resolved":False if path_unknown else gates.get("path_order"),
            "tool_direction_allowed":AND(gates.get("direction_allowed"),gates.get("timeframe")),
            "special_risk_resolved":gates.get("liquidity_valuation"),
        },
        "independent":{
            "signal":AND(gates.get("trigger"),gates.get("confirm")),
            "entry_path_current":AND(gates.get("confirmation_boundary"),quote_fact,active_now),
            "specific_conditions":AND(gates.get("history"),gates.get("zone"),gates.get("target"),
                                      gates.get("price_order"),gates.get("active")),
            "adx_pass":event.adx_pass,
        },
        "risk_flags":list(event.flags),"notes":list(event.notes),
        **({"sixth_close_history_freshness":1} if any(x.get("history_freshness")==1 for x in event.transitions) else {}),
        "observation_only":"ADX_OBSERVATION_ONLY" in event.flags,
        "production_g_evidence":dict(evidence) if evidence is not None else None,
        "formal_path_rr_evidence":(evidence or {}).get("formal_path_rr_evidence"),
        "g_execution_clock_evidence":(evidence or {}).get("g_execution_clock_evidence"),
    }
    costs=event.execution_costs or {}
    if rr_verified is True and event.rr_net is not None:
        plan["execution_binding"]=make_execution_binding(plan,first_reference=event.confirmation_price,
            current_quote=event.current_quote,cost_win=costs.get("c_win"),cost_loss=costs.get("c_loss"),
            basis_payload=costs.get("cost_basis"),target_geometry=geometry,source=source)
    else:plan["execution_binding"]=None
    return plan
